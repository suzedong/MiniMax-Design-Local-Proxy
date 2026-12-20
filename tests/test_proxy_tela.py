from __future__ import annotations

import asyncio
import base64
import json
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch
from urllib.parse import urlsplit

import httpx
from fastapi import BackgroundTasks
from proxy_state_support import (
    ROOT,
    FakeComfyUIClient,
    ProxyStateTestCase,
    proxy,
)

import storyboard
import tela
from workflows import WorkflowManager


class FakeTelaClient:
    clients: list[FakeTelaClient] = []
    preflight_error: Exception | None = None
    generate_error: Exception | None = None
    edit_error: Exception | None = None
    upscale_error: Exception | None = None
    download_error: Exception | None = None
    video_create_error: Exception | None = None
    video_wait_error: Exception | None = None
    video_download_error: Exception | None = None
    video_delete_error: Exception | None = None
    video_id = "vid-fake"
    generate_started: asyncio.Event | None = None
    block_generate: asyncio.Event | None = None
    video_create_started: asyncio.Event | None = None
    block_video_create: asyncio.Event | None = None
    video_wait_started: asyncio.Event | None = None
    block_video_wait: asyncio.Event | None = None
    generate_calls: list[dict] = []
    edit_calls: list[dict] = []
    upscale_calls: list[dict] = []
    download_calls: list[str] = []
    preflight_calls: list[str] = []
    create_video_calls: list[dict] = []
    wait_video_calls: list[str] = []
    download_video_calls: list[str] = []
    delete_video_calls: list[str] = []
    close_calls: list[str] = []

    @classmethod
    def reset(cls) -> None:
        cls.clients = []
        cls.preflight_error = None
        cls.generate_error = None
        cls.edit_error = None
        cls.upscale_error = None
        cls.download_error = None
        cls.video_create_error = None
        cls.video_wait_error = None
        cls.video_download_error = None
        cls.video_delete_error = None
        cls.video_id = "vid-fake"
        cls.generate_started = None
        cls.block_generate = None
        cls.video_create_started = None
        cls.block_video_create = None
        cls.video_wait_started = None
        cls.block_video_wait = None
        cls.generate_calls = []
        cls.edit_calls = []
        cls.upscale_calls = []
        cls.download_calls = []
        cls.preflight_calls = []
        cls.create_video_calls = []
        cls.wait_video_calls = []
        cls.download_video_calls = []
        cls.delete_video_calls = []
        cls.close_calls = []

    def __init__(self, base_url: str, settings: dict, output_dir: Path):
        self.base_url = base_url
        self.settings = settings
        self.output_dir = output_dir
        self.model = settings.get("model") or tela.DEFAULT_TELA_MODEL
        self.video_model = (
            settings.get("video_model") or tela.DEFAULT_TELA_VIDEO_MODEL
        )
        self.video_ref_model = (
            settings.get("video_ref_model") or tela.DEFAULT_TELA_VIDEO_REF_MODEL
        )
        self.upscaler = settings.get(
            "upscaler", tela.DEFAULT_TELA_UPSCALER
        )
        self.closed = False
        type(self).clients.append(self)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        await self.aclose()

    async def aclose(self) -> None:
        self.closed = True
        type(self).close_calls.append(self.base_url)

    async def preflight(self, capability: str = "image") -> None:
        type(self).preflight_calls.append(capability)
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

    async def upscale(
        self, *, body: dict, deadline: float
    ) -> tela.TelaImage:
        type(self).upscale_calls.append({"body": body, "deadline": deadline})
        if type(self).upscale_error is not None:
            raise type(self).upscale_error
        return tela.TelaImage(
            "img-upscale-fake",
            f"{self.base_url}/v1/images/img-upscale-fake/content",
            "2048x2048",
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

    async def create_video(self, body: dict, deadline: float) -> str:
        type(self).create_video_calls.append({"body": body, "deadline": deadline})
        if type(self).video_create_started is not None:
            type(self).video_create_started.set()
        if type(self).block_video_create is not None:
            await type(self).block_video_create.wait()
        if type(self).video_create_error is not None:
            raise type(self).video_create_error
        return type(self).video_id

    async def wait_video(self, video_id: str, deadline: float) -> dict:
        type(self).wait_video_calls.append(video_id)
        if type(self).video_wait_started is not None:
            type(self).video_wait_started.set()
        if type(self).block_video_wait is not None:
            await type(self).block_video_wait.wait()
        if type(self).video_wait_error is not None:
            raise type(self).video_wait_error
        return {"id": video_id, "status": "completed"}

    async def download_video(
        self, video_id: str, deadline: float
    ) -> tela.TelaOutputFile:
        type(self).download_video_calls.append(video_id)
        if type(self).video_download_error is not None:
            raise type(self).video_download_error
        path = self.output_dir / f".tela-{uuid.uuid4().hex}.mp4"
        path.write_bytes(b"tela-video-content")
        return tela.TelaOutputFile(
            path=path,
            filename=f"tela-{video_id}.mp4",
            media_type="video/mp4",
        )

    async def delete_video(self, video_id: str, deadline: float) -> None:
        type(self).delete_video_calls.append(video_id)
        if type(self).video_delete_error is not None:
            raise type(self).video_delete_error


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

    def test_panorama_t2i_is_allowed_without_reference_canvas(self) -> None:
        def route(payload: dict, **overrides):
            values = {
                "enabled": True,
                "kind": "image",
                "provider": "openai",
                "payload": payload,
                "vibe_dag_id": None,
                "workflow_provider": "panorama",
                "is_t2i": True,
            }
            values.update(overrides)
            return tela.t2i_route_key(**values)

        self.assertEqual(route({"prompt": "panorama"}), "image.t2i")
        self.assertIsNone(route({"prompt": "panorama"}, enabled=False))
        self.assertIsNone(route({"prompt": "panorama"}, provider="minimax"))
        self.assertIsNone(
            route({"prompt": "panorama"}, workflow_provider="qwen")
        )
        self.assertIsNone(route({"prompt": "panorama"}, is_t2i=False))
        self.assertIsNone(
            route(
                {"prompt": "panorama", "panorama_reference": "data:image/png;base64,"}
            )
        )
        self.assertIsNone(route({"prompt": "panorama", "n": 2}))

    def test_reference_payload_is_not_t2i(self) -> None:
        manager = proxy.manager
        self.assertTrue(manager.is_text_to_image({"prompt": "cat"}))
        self.assertFalse(
            manager.is_text_to_image(
                {"prompt": "cat", "reference_images": ["https://example.test/a.png"]}
            )
        )

    def test_edit_route_key_requires_enabled_and_plain_image_edit(self) -> None:
        def route(payload: dict, **overrides):
            values = {
                "enabled": True,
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
        self.assertIsNone(route({"prompt": "cat"}, kind="video"))
        self.assertIsNone(route({"prompt": "cat"}, provider="openai"))
        self.assertIsNone(route({"prompt": "cat"}, provider="seedream"))
        self.assertEqual(
            route({"prompt": "cat"}, provider="nano_banana"), "image.edit"
        )
        self.assertEqual(
            route(
                {"prompt": "cat", "org_input": "reference"},
                provider="nano_banana",
            ),
            "image.edit",
        )
        self.assertIsNone(
            route(
                {"prompt": "cat"},
                provider="nano_banana",
                workflow_provider="nano_outpaint",
            )
        )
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

    def test_exact_storyboard_dag_can_use_t2i_and_edit(self) -> None:
        payload = {"prompt": "四格故事板", "_storyboard": {"rows": 2}}
        self.assertEqual(
            tela.t2i_route_key(
                enabled=True,
                kind="image",
                provider="minimax",
                payload=payload,
                vibe_dag_id=storyboard.DAG_ID,
                workflow_provider="storyboard",
                is_t2i=True,
            ),
            "image.t2i",
        )
        self.assertEqual(
            tela.edit_route_key(
                enabled=True,
                kind="image",
                provider="minimax",
                payload=payload,
                vibe_dag_id=storyboard.DAG_ID,
                workflow_provider="storyboard",
                is_t2i=False,
                reference_count=1,
            ),
            "image.edit",
        )
        self.assertIsNone(
            tela.t2i_route_key(
                enabled=True,
                kind="image",
                provider="minimax",
                payload={"prompt": "四格故事板", "_storyboard": "invalid"},
                vibe_dag_id=storyboard.DAG_ID,
                workflow_provider="storyboard",
                is_t2i=True,
            )
        )
        self.assertIsNone(
            tela.t2i_route_key(
                enabled=True,
                kind="image",
                provider="minimax",
                payload={**payload, "erase_mask": {}},
                vibe_dag_id=storyboard.DAG_ID,
                workflow_provider="storyboard",
                is_t2i=True,
            )
        )

    def test_exact_multi_shot_dag_h3_engine_form_can_use_tela_edit(self) -> None:
        payload = {
            "prompt": "right side view high-angle shot close-up",
            "camera_prompt": "<sks> right side view high-angle shot close-up",
            "image_url": "https://example.test/room.png",
            "horizontal_angle": 90,
            "vertical_angle": 45,
            "zoom": 10,
        }
        values = {
            "enabled": True,
            "kind": "image",
            "provider": "minimax",
            "payload": payload,
            "vibe_dag_id": proxy.design_vibe.DAG_ID,
            "workflow_provider": None,
            "is_t2i": False,
            "reference_count": 1,
        }
        self.assertEqual(tela.edit_route_key(**values), "image.edit")
        self.assertIsNone(
            tela.edit_route_key(**{**values, "enabled": False})
        )
        self.assertIsNone(
            tela.edit_route_key(
                **{**values, "workflow_provider": "multi_shot_qwen"}
            )
        )
        t2i_values = {key: value for key, value in values.items() if key != "reference_count"}
        self.assertIsNone(tela.t2i_route_key(**{**t2i_values, "is_t2i": True}))
        self.assertIsNone(
            tela.edit_route_key(
                **{**values, "vibe_dag_id": "another-dag"}
            )
        )
        for marker in (None, "", "   ", 1):
            with self.subTest(camera_prompt=marker):
                self.assertIsNone(
                    tela.edit_route_key(
                        **{**values, "payload": {**payload, "camera_prompt": marker}}
                    )
                )
        without_marker = {key: value for key, value in payload.items() if key != "camera_prompt"}
        self.assertIsNone(
            tela.edit_route_key(**{**values, "payload": without_marker})
        )
        self.assertIsNone(
            tela.edit_route_key(**{**values, "vibe_dag_id": None})
        )
        self.assertIsNone(
            tela.edit_route_key(
                **{**values, "payload": {**payload, "mask": "x"}}
            )
        )
        self.assertIsNone(
            tela.edit_route_key(
                **{**values, "payload": {**payload, "n": 2}}
            )
        )
        self.assertIsNone(
            tela.edit_route_key(
                **{**values, "payload": {**payload, "prompt": " "}}
            )
        )
        self.assertIsNone(tela.edit_route_key(**{**values, "reference_count": 0}))
        self.assertIsNone(tela.edit_route_key(**{**values, "reference_count": 17}))

    def test_exact_relight_dag_h3_engine_form_can_use_tela_edit(self) -> None:
        payload = proxy.design_vibe.relight_image_request(
            {
                "inputs": {
                    "input_img": "https://example.test/room.png",
                    "light1": json.dumps(
                        {
                            "lightType": "spotlight",
                            "lightness": "8.0",
                            "azimuth": "90",
                            "elevation": "45",
                            "kelvin": "3200",
                        }
                    ),
                }
            }
        )
        values = {
            "enabled": True,
            "kind": "image",
            "provider": "minimax",
            "payload": payload,
            "vibe_dag_id": proxy.design_vibe.RELIGHT_DAG_ID,
            "workflow_provider": None,
            "is_t2i": False,
            "reference_count": 1,
        }
        self.assertEqual(tela.edit_route_key(**values), "image.edit")
        self.assertEqual(
            tela.edit_route_key(**{**values, "reference_count": 2}),
            "image.edit",
        )
        self.assertIsNone(tela.edit_route_key(**{**values, "enabled": False}))
        self.assertIsNone(
            tela.edit_route_key(
                **{**values, "workflow_provider": "relight_qwen2509"}
            )
        )
        t2i_values = {
            key: value for key, value in values.items() if key != "reference_count"
        }
        self.assertIsNone(tela.t2i_route_key(**{**t2i_values, "is_t2i": True}))
        self.assertIsNone(
            tela.edit_route_key(**{**values, "vibe_dag_id": "another-dag"})
        )
        self.assertIsNone(
            tela.edit_route_key(**{**values, "vibe_dag_id": None})
        )
        for marker in (None, True, "1", 1.5):
            with self.subTest(relight_light_count=marker):
                self.assertIsNone(
                    tela.edit_route_key(
                        **{
                            **values,
                            "payload": {**payload, "relight_light_count": marker},
                        }
                    )
                )
        for marker in (None, 1, "", ["default"]):
            with self.subTest(relight_background=marker):
                self.assertIsNone(
                    tela.edit_route_key(
                        **{
                            **values,
                            "payload": {**payload, "relight_background": marker},
                        }
                    )
                )
        without_markers = {
            key: value
            for key, value in payload.items()
            if key not in ("relight_light_count", "relight_background")
        }
        self.assertIsNone(
            tela.edit_route_key(**{**values, "payload": without_markers})
        )
        self.assertIsNone(
            tela.edit_route_key(**{**values, "payload": {**payload, "mask": "x"}})
        )
        self.assertIsNone(
            tela.edit_route_key(**{**values, "payload": {**payload, "n": 2}})
        )
        self.assertIsNone(
            tela.edit_route_key(**{**values, "payload": {**payload, "prompt": " "}})
        )
        self.assertIsNone(tela.edit_route_key(**{**values, "reference_count": 0}))
        self.assertIsNone(tela.edit_route_key(**{**values, "reference_count": 17}))

    def test_enhance_route_requires_single_image_and_valid_resize(self) -> None:
        def route(payload: dict, **overrides):
            values = {
                "enabled": True,
                "kind": "image",
                "provider": "enhance",
                "workflow_provider": None,
                "is_t2i": False,
                "reference_count": 1,
                "payload": payload,
            }
            values.update(overrides)
            return tela.enhance_route_key(**values)

        self.assertEqual(
            route({"target_width": 2048, "target_height": 1024}),
            "image.enhance",
        )
        self.assertEqual(route({"multiple": 2}), "image.enhance")
        self.assertEqual(route({"multiple": 2.5}), "image.enhance")
        self.assertIsNone(route({"multiple": 2}, enabled=False))
        self.assertIsNone(route({"multiple": 2}, provider="minimax"))
        self.assertIsNone(route({"multiple": 2}, workflow_provider="enhance"))
        self.assertIsNone(route({"multiple": 2}, is_t2i=True))
        self.assertIsNone(route({"multiple": 2}, reference_count=0))
        self.assertIsNone(route({"multiple": 2}, reference_count=2))
        self.assertIsNone(route({"multiple": 2, "n": 2}))
        self.assertIsNone(route({}))
        self.assertIsNone(route({"target_width": 2048}))
        for value in (0, -1, "invalid", float("nan"), float("inf")):
            with self.subTest(multiple=value):
                self.assertIsNone(route({"multiple": value}))
        for width, height in ((0, 1024), (2048, -1), ("bad", 1024)):
            with self.subTest(width=width, height=height):
                self.assertIsNone(
                    route({"target_width": width, "target_height": height})
                )

    def test_video_route_distinguishes_supported_and_unsupported_modes(self) -> None:
        def route(payload: dict, **overrides):
            references = proxy.manager.reference_sources(payload)
            values = {
                "enabled": True,
                "kind": "video",
                "provider": "minimax_v3",
                "payload": payload,
                "workflow_provider": None,
                "workflow_mode": proxy.manager.video_workflow_mode(
                    payload, references
                ),
                "reference_count": len(references),
            }
            values.update(overrides)
            return tela.video_route_key(**values)

        self.assertEqual(route({"prompt": "cat"}), "video.t2v")
        self.assertEqual(
            route({"prompt": "cat", "model": "MiniMax_H3"}), "video.t2v"
        )
        self.assertIsNone(route({"prompt": "cat"}, enabled=False))
        self.assertIsNone(route({"prompt": "cat"}, kind="image"))
        self.assertIsNone(route({"prompt": "cat"}, provider="continuation"))
        self.assertIsNone(route({"prompt": "cat"}, workflow_provider="r2v"))
        self.assertIsNone(route({"prompt": "cat", "model": "h3-max"}))
        self.assertIsNone(route({"prompt": " "}))

        for key in ("first_frame_image", "last_frame_image"):
            with self.subTest(keyframe=key):
                self.assertEqual(
                    route({"prompt": "cat", key: "media"}),
                    tela.TELA_KEYFRAME_ROUTE,
                )
        self.assertEqual(
            route(
                {
                    "prompt": "cat",
                    "first_frame_image": "first",
                    "last_frame_image": "last",
                }
            ),
            tela.TELA_KEYFRAME_ROUTE,
        )
        for key in (
            "reference_images",
            "image_paths",
            "image_urls",
            "images",
            "reference_image_urls",
            "image_url",
            "image",
        ):
            with self.subTest(reference=key):
                self.assertEqual(
                    route({"prompt": "cat", key: ["media"]}),
                    tela.TELA_R2V_ROUTE,
                )
        self.assertEqual(
            route(
                {
                    "prompt": "cat",
                    "reference_images": ["a", "b", "c", "d"],
                }
            ),
            None,
        )
        self.assertEqual(
            route(
                {
                    "prompt": "cat",
                    "reference_images": ["a", "b", "c", "d"],
                    "reference_audios": ["audio"],
                }
            ),
            tela.TELA_R2V_ROUTE,
        )
        self.assertEqual(
            route(
                {
                    "prompt": "cat",
                    "reference_images": ["a"],
                    "reference_mode": "multiframe_reference",
                }
            ),
            None,
        )
        for key in (
            "reference_videos",
            "reference_audios",
            "video_url",
            "videoContinuationPath",
        ):
            with self.subTest(unsupported=key):
                self.assertIsNone(route({"prompt": "cat", key: ["media"]}))
        self.assertEqual(
            route(
                {
                    "prompt": "cat",
                    "first_frame_image": None,
                    "reference_images": [],
                    "reference_videos": [],
                    "reference_audios": [],
                }
            ),
            "video.t2v",
        )

    def test_design_t2v_parameters_and_request_body_conversion(self) -> None:
        manager = WorkflowManager(ROOT / "config.yaml")
        payload = {
            "prompt": "一只猫在窗边转身",
            "model": "minimax-h3",
            "duration": 6,
            "resolution": "2K",
            "ratio": "16:9",
            "generate_audio": True,
            "seed": 7,
        }
        spec = manager.spec_for("video", "minimax_v3", payload)
        parameters = manager.tela_video_parameters(spec, payload)
        self.assertEqual(parameters, (1536, 864, 144, 7))
        body = tela.build_video_body(
            model="minimax-h3-fl2va-int4.safetensors",
            prompt=payload["prompt"],
            width=parameters[0],
            height=parameters[1],
            frames=parameters[2],
            seed=parameters[3],
            audio=proxy._tela_audio_mode(payload),
        )
        self.assertEqual(
            body,
            {
                "model": "minimax-h3-fl2va-int4.safetensors",
                "prompt": payload["prompt"],
                "size": "1536x864",
                "frames": 144,
                "seed": 7,
                "audio": "generate",
            },
        )
        default_payload = dict(payload)
        default_payload.pop("seed")
        default_parameters = manager.tela_video_parameters(spec, default_payload)
        self.assertIsNotNone(default_parameters)
        self.assertIsInstance(default_parameters[3], int)

        adaptive_payload = dict(payload, ratio="adaptive")
        adaptive_spec = manager.spec_for("video", "minimax_v3", adaptive_payload)
        self.assertIsNone(
            manager.tela_video_parameters(adaptive_spec, adaptive_payload)
        )

    def test_tela_video_audio_mapping(self) -> None:
        self.assertEqual(proxy._tela_audio_mode({}), "generate")
        self.assertEqual(
            proxy._tela_audio_mode({"generate_audio": False}), "none"
        )
        self.assertEqual(proxy._tela_audio_mode({"audio": "none"}), "none")
        self.assertEqual(
            proxy._tela_audio_mode(
                {"generate_audio": True, "audio": "none"}
            ),
            "generate",
        )
        self.assertIsNone(proxy._tela_audio_mode({"generate_audio": "invalid"}))

    def test_enhance_parameters_prefer_target_dimensions(self) -> None:
        manager = proxy.manager
        self.assertEqual(
            manager.tela_enhance_parameters(
                {
                    "target_width": "2048",
                    "target_height": 1024,
                    "multiple": 4,
                }
            ),
            (2048, 1024, None),
        )
        self.assertEqual(
            manager.tela_enhance_parameters({"multiple": 2.5}),
            (None, None, 2.5),
        )
        self.assertEqual(
            manager.tela_enhance_parameters({}),
            (None, None, None),
        )

    def test_eight_specialized_image_capabilities_are_excluded_from_tela(self) -> None:
        cases = (
            (
                "redraw",
                {
                    "provider": "seedream",
                    "workflow_provider": "seedream_redraw",
                    "payload": {"prompt": "cat", "erase_mask": {}},
                },
            ),
            (
                "erase",
                {
                    "provider": "seedream",
                    "workflow_provider": "seedream_erase",
                    "payload": {"prompt": "cat", "erase_mask": {}},
                },
            ),
            (
                "panorama",
                {
                    "provider": "openai",
                    "workflow_provider": "panorama",
                    "payload": {"prompt": "cat", "panorama_reference": "reference"},
                },
            ),
            (
                "outpaint",
                {
                    "provider": "nano_banana",
                    "workflow_provider": "nano_outpaint",
                    "payload": {"prompt": "cat", "org_input": "reference"},
                },
            ),
            ("remove_background", {"provider": "remove-background"}),
            ("layer_decompose", {"provider": "layer-decompose"}),
            ("multi_shot", {"vibe_dag_id": proxy.design_vibe.DAG_ID}),
            ("relight", {"vibe_dag_id": proxy.design_vibe.RELIGHT_DAG_ID}),
        )
        base = {
            "enabled": True,
            "kind": "image",
            "provider": "minimax",
            "payload": {"prompt": "cat"},
            "vibe_dag_id": None,
            "workflow_provider": None,
        }
        for name, overrides in cases:
            values = {**base, **overrides}
            with self.subTest(capability=name, route="t2i"):
                self.assertIsNone(tela.t2i_route_key(**values, is_t2i=True))
            with self.subTest(capability=name, route="edit"):
                self.assertIsNone(
                    tela.edit_route_key(
                        **values,
                        is_t2i=False,
                        reference_count=1,
                    )
                )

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

    def test_production_panorama_t2i_dimensions_match_comfy_context(self) -> None:
        manager = WorkflowManager(ROOT / "config.yaml")
        for size, expected in (
            ("2880x1440", (2880, 1440)),
            ("4096x2048", (4096, 2048)),
        ):
            with self.subTest(size=size):
                payload = {
                    "prompt": "360-degree equirectangular panorama",
                    "model": "gpt-image-2",
                    "size": size,
                    "target_width": expected[0],
                    "target_height": expected[1],
                    "seed": 11,
                    "n": 1,
                }
                spec = manager.spec_for("image", "panorama", payload)
                self.assertEqual(
                    manager.tela_t2i_parameters(spec, payload),
                    (*expected, 11),
                )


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

    def occupy_comfyui(self) -> None:
        """占满全部 ComfyUI 实例，制造“所有实例都忙”的场景。"""
        for url in proxy.comfy_pool.urls:
            proxy.comfy_pool.acquire(url)

    def release_comfyui(self) -> None:
        for url in proxy.comfy_pool.urls:
            proxy.comfy_pool.release(url)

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
            health["tela"]["instances"],
            {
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
        )
        self.assertIs(health["tela"]["enabled"], True)
        service = health["tela"]["service"]
        self.assertIsInstance(service, dict)
        self.assertIn("state", service)
        self.assertIn("mode", service)

        pool.enabled = False
        disabled = await proxy.health()
        self.assertFalse(disabled["tela"]["enabled"])

    async def post_tela_action(self, payload: dict, *, token: str | None = "auto"):
        headers = [(b"content-type", b"application/json")]
        if token == "auto":
            headers.append(
                (b"x-proxy-process-token", str(proxy.PROCESS_START_TOKEN).encode())
            )
        elif token is not None:
            headers.append((b"x-proxy-process-token", token.encode()))
        body = json.dumps(payload).encode("utf-8")
        status, raw, _ = await self.asgi_call(
            proxy.app, [body], "/__proxy/tela/action", headers=headers
        )
        return status, json.loads(raw.decode("utf-8"))

    # 沙箱/无 ps 权限环境无法读取真实启动令牌，注入确定值验证校验逻辑本身。
    @patch.object(proxy, "PROCESS_START_TOKEN", "test-process-token")
    async def test_tela_action_endpoint_validates_token_and_payload(self) -> None:
        status, data = await self.post_tela_action({"action": "check"}, token=None)
        self.assertEqual(status, 403)
        self.assertIn("令牌", data["error"])

        fake = SimpleNamespace(
            managed=True,
            endpoint="http://127.0.0.1:8765",
            snapshot=lambda: {"managed": True, "state": "stopped"},
            start=Mock(),
            stop=Mock(),
        )
        with patch.object(proxy, "local_tela", fake):
            status, data = await self.post_tela_action({"action": "bogus"})
            self.assertEqual(status, 400)
            self.assertIn("未知", data["error"])
            status, raw, _ = await self.asgi_call(
                proxy.app,
                [b"not-json"],
                "/__proxy/tela/action",
                headers=[
                    (b"content-type", b"application/json"),
                    (b"x-proxy-process-token", str(proxy.PROCESS_START_TOKEN).encode()),
                ],
            )
            self.assertEqual(status, 400)
            self.assertIn("JSON", raw.decode("utf-8"))

        unmanaged = SimpleNamespace(
            managed=False,
            snapshot=lambda: {"managed": False, "state": "unconfigured"},
        )
        with patch.object(proxy, "local_tela", unmanaged):
            status, data = await self.post_tela_action({"action": "start"})
            self.assertEqual(status, 409)
            self.assertIn("根目录", data["error"])
            self.assertFalse(data["tela"]["managed"])

    @patch.object(proxy, "PROCESS_START_TOKEN", "test-process-token")
    async def test_tela_action_check_probes_health_and_models(self) -> None:
        fake = SimpleNamespace(
            managed=True,
            endpoint="http://127.0.0.1:8765",
            snapshot=lambda: {"managed": True, "state": "ready", "pid": 77},
        )
        with patch.object(proxy, "local_tela", fake), patch.object(
            proxy,
            "_probe_tela_health",
            new=AsyncMock(return_value=(True, "ok")),
        ) as health_probe, patch.object(
            proxy,
            "_probe_tela_models",
            new=AsyncMock(return_value=(True, "model ok")),
        ) as model_probe:
            status, data = await self.post_tela_action({"action": "check"})
            self.assertEqual(status, 200)
            self.assertTrue(data["ok"])
            self.assertEqual(data["detail"], "model ok")
            self.assertTrue(data["health"])
            health_probe.assert_awaited_once_with("http://127.0.0.1:8765")
            model_probe.assert_awaited_once_with("http://127.0.0.1:8765")

        with patch.object(proxy, "local_tela", fake), patch.object(
            proxy,
            "_probe_tela_health",
            new=AsyncMock(return_value=(True, "ok")),
        ), patch.object(
            proxy,
            "_probe_tela_models",
            new=AsyncMock(return_value=(False, f"未列出 {tela.DEFAULT_TELA_MODEL}")),
        ):
            status, data = await self.post_tela_action({"action": "check"})
            self.assertEqual(status, 200)
            self.assertFalse(data["ok"])
            self.assertIn(tela.DEFAULT_TELA_MODEL, data["detail"])

        with patch.object(proxy, "local_tela", fake), patch.object(
            proxy,
            "_probe_tela_health",
            new=AsyncMock(return_value=(False, "connection refused")),
        ):
            status, data = await self.post_tela_action({"action": "check"})
            self.assertEqual(status, 200)
            self.assertFalse(data["ok"])
            self.assertFalse(data["health"])
            self.assertIn("未就绪", data["detail"])
            self.assertIn("connection refused", data["detail"])

    @patch.object(proxy, "PROCESS_START_TOKEN", "test-process-token")
    async def test_tela_action_start_stop_restart_sequence(self) -> None:
        events: list[str] = []

        class FakeService:
            managed = True
            endpoint = "http://127.0.0.1:8765"

            def snapshot(self):
                return {
                    "managed": True,
                    "state": "starting" if events and events[-1] == "start" else "stopped",
                }

            def start(self):
                events.append("start")

            def stop(self):
                events.append("stop")

        fake = FakeService()
        with patch.object(proxy, "local_tela", fake):
            status, data = await self.post_tela_action({"action": "start"})
            self.assertEqual(status, 200)
            self.assertTrue(data["ok"])
            self.assertEqual(events, ["start"])
            self.assertFalse(proxy.tela_pool.cached_preflight("http://127.0.0.1:8765")[0])

            status, _ = await self.post_tela_action({"action": "restart"})
            self.assertEqual(status, 200)
            self.assertEqual(events, ["start", "stop", "start"])
            self.assertFalse(proxy.tela_pool.cached_preflight("http://127.0.0.1:8765")[0])

            status, _ = await self.post_tela_action({"action": "stop"})
            self.assertEqual(status, 200)
            self.assertEqual(events, ["start", "stop", "start", "stop"])

    @patch.object(proxy, "PROCESS_START_TOKEN", "test-process-token")
    async def test_tela_action_maps_start_error_to_conflict(self) -> None:
        def fail():
            raise proxy.tela_service.TelaServiceError("tela serve 启动失败：boom")

        fake = SimpleNamespace(
            managed=True,
            endpoint="http://127.0.0.1:8765",
            snapshot=lambda: {"managed": True, "state": "error"},
            start=fail,
            stop=Mock(),
        )
        with patch.object(proxy, "local_tela", fake):
            status, data = await self.post_tela_action({"action": "start"})
            self.assertEqual(status, 409)
            self.assertIn("boom", data["error"])
            self.assertEqual(data["tela"]["state"], "error")

    async def test_probe_tela_health_requires_ready_flag_during_weight_load(self) -> None:
        responses = [
            (200, {"ok": True, "ready": False, "status": "loading", "version": "0.5.21"}),
            (200, {"ok": True, "ready": True, "status": "ok", "version": "0.5.21"}),
            (200, {"ok": True, "status": "loading"}),
            (200, {"ok": True}),
            (503, {"error": "loading"}),
            (200, ["unexpected"]),
        ]
        seen: list[int] = []

        def handler(request: httpx.Request) -> httpx.Response:
            status, body = responses[len(seen)]
            seen.append(request.url.path == "/health")
            return httpx.Response(status, json=body)

        real_client = httpx.AsyncClient

        def factory(**kwargs):
            kwargs["transport"] = httpx.MockTransport(handler)
            return real_client(**kwargs)

        with patch.object(proxy.httpx, "AsyncClient", side_effect=factory):
            ok, detail = await proxy._probe_tela_health("http://tela.test")
            self.assertFalse(ok)
            self.assertIn("尚未就绪", detail)
            self.assertIn("loading", detail)
            ok, detail = await proxy._probe_tela_health("http://tela.test")
            self.assertTrue(ok)
            self.assertIsNone(detail)
            ok, detail = await proxy._probe_tela_health("http://tela.test")
            self.assertFalse(ok)
            self.assertIn("loading", detail)
            # 旧版 /health 只有 ok=true 且没有 ready/status 时仍视为就绪。
            ok, detail = await proxy._probe_tela_health("http://tela.test")
            self.assertTrue(ok)
            self.assertIsNone(detail)
            ok, detail = await proxy._probe_tela_health("http://tela.test")
            self.assertFalse(ok)
            self.assertIn("HTTP 503", detail)
            ok, detail = await proxy._probe_tela_health("http://tela.test")
            self.assertFalse(ok)
            self.assertIn("格式异常", detail)
        self.assertTrue(all(seen))

    async def test_ensure_managed_tela_ready_starts_and_probes(self) -> None:
        state = {"value": {"state": "stopped", "pid": None}}

        def start():
            state["value"] = {"state": "starting", "pid": 77}

        fake = SimpleNamespace(
            managed=True,
            enabled=True,
            endpoint="http://127.0.0.1:8765",
            start_timeout_seconds=5.0,
            studio_running=Mock(return_value=False),
            snapshot=Mock(side_effect=lambda: dict(state["value"])),
            start=Mock(side_effect=start),
            mark_ready=Mock(),
            touch=Mock(),
            mark_start_failed=Mock(),
            stop=Mock(),
        )
        with patch.object(proxy, "local_tela", fake), patch.object(
            proxy.tela_pool, "clear_preflight"
        ) as clear_preflight, patch.object(
            proxy, "_probe_tela_health", new=AsyncMock(return_value=(True, "ok"))
        ) as probe:
            ready = await proxy._ensure_managed_tela_ready()
        self.assertTrue(ready)
        fake.start.assert_called_once_with()
        probe.assert_awaited_once_with("http://127.0.0.1:8765")
        fake.mark_ready.assert_called_once_with()
        fake.touch.assert_called_once_with()
        self.assertGreaterEqual(clear_preflight.call_count, 1)

    async def test_ensure_managed_tela_ready_rejects_studio_and_disabled(self) -> None:
        fake = SimpleNamespace(
            managed=True,
            enabled=False,
            endpoint="http://127.0.0.1:8765",
            start_timeout_seconds=5.0,
            studio_running=Mock(return_value=False),
            snapshot=Mock(return_value={"state": "stopped", "pid": None}),
            start=Mock(),
            mark_ready=Mock(),
            touch=Mock(),
            mark_start_failed=Mock(),
            stop=Mock(),
            note_studio_conflict=Mock(),
        )
        with patch.object(proxy, "local_tela", fake):
            with self.assertRaisesRegex(proxy.tela_service.TelaServiceError, "总开关"):
                await proxy._ensure_managed_tela_ready()
            fake.start.assert_not_called()

        fake.enabled = True
        fake.studio_running = Mock(return_value=True)
        with patch.object(proxy, "local_tela", fake):
            with self.assertRaisesRegex(
                proxy.tela_service.TelaServiceError, "Tela-H3-Studio"
            ):
                await proxy._ensure_managed_tela_ready()
        fake.start.assert_not_called()

    async def test_ensure_managed_tela_ready_reports_process_exit(self) -> None:
        def start():
            pass

        fake = SimpleNamespace(
            managed=True,
            enabled=True,
            endpoint="http://127.0.0.1:8765",
            start_timeout_seconds=5.0,
            studio_running=Mock(return_value=False),
            snapshot=Mock(
                return_value={"state": "starting", "pid": None, "last_error": "退出码 9"}
            ),
            start=Mock(side_effect=start),
            mark_ready=Mock(),
            touch=Mock(),
            mark_start_failed=Mock(),
            stop=Mock(),
        )
        with patch.object(proxy, "local_tela", fake), patch.object(
            proxy.tela_pool, "clear_preflight"
        ), patch.object(proxy, "_probe_tela_health", new=AsyncMock()):
            with self.assertRaisesRegex(proxy.tela_service.TelaServiceError, "退出码 9"):
                await proxy._ensure_managed_tela_ready()
        fake.mark_start_failed.assert_called_once_with("退出码 9")

    async def test_ensure_managed_tela_ready_timeout_stops_process(self) -> None:
        state = {"value": {"state": "stopped", "pid": None}}

        def start():
            state["value"] = {"state": "starting", "pid": 77}

        fake = SimpleNamespace(
            managed=True,
            enabled=True,
            endpoint="http://127.0.0.1:8765",
            start_timeout_seconds=0.0,
            studio_running=Mock(return_value=False),
            snapshot=Mock(side_effect=lambda: dict(state["value"])),
            start=Mock(side_effect=start),
            mark_ready=Mock(),
            touch=Mock(),
            mark_start_failed=Mock(),
            stop=Mock(),
        )
        with patch.object(proxy, "local_tela", fake), patch.object(
            proxy.tela_pool, "clear_preflight"
        ), patch.object(
            proxy, "_probe_tela_health", new=AsyncMock(return_value=(False, "down"))
        ), patch("proxy.asyncio.sleep", new=AsyncMock()):
            with self.assertRaisesRegex(proxy.tela_service.TelaServiceError, "超时"):
                await proxy._ensure_managed_tela_ready()
        fake.stop.assert_called_once()
        kwargs = fake.stop.call_args.kwargs
        self.assertFalse(kwargs["clear_wanted"])
        self.assertEqual(kwargs["next_state"], "error")

    async def test_yield_tela_for_studio_respects_active_tasks(self) -> None:
        fake = SimpleNamespace(
            managed=True,
            note_studio_conflict=Mock(),
            snapshot=Mock(return_value={"pid": 77}),
            stop=Mock(),
        )
        pool = SimpleNamespace(active_counts=lambda: {"node": 0}, clear_preflight=Mock())
        with patch.object(proxy, "local_tela", fake), patch.object(proxy, "tela_pool", pool):
            await proxy._yield_tela_for_studio()
        fake.note_studio_conflict.assert_called_once()
        fake.stop.assert_called_once()
        self.assertFalse(fake.stop.call_args.kwargs["clear_wanted"])
        self.assertEqual(fake.stop.call_args.kwargs["next_state"], "conflict")
        pool.clear_preflight.assert_called_once()

        fake = SimpleNamespace(
            managed=True,
            note_studio_conflict=Mock(),
            snapshot=Mock(return_value={"pid": 77}),
            stop=Mock(),
        )
        pool = SimpleNamespace(active_counts=lambda: {"node": 1}, clear_preflight=Mock())
        with patch.object(proxy, "local_tela", fake), patch.object(proxy, "tela_pool", pool):
            await proxy._yield_tela_for_studio()
        fake.note_studio_conflict.assert_called_once()
        fake.stop.assert_not_called()
        pool.clear_preflight.assert_not_called()

    async def test_managed_tela_boot_start_respects_enabled_and_existing_process(self) -> None:
        fake = SimpleNamespace(
            enabled=True,
            snapshot=Mock(return_value={"pid": None, "state": "stopped"}),
            start=Mock(),
        )
        pool = SimpleNamespace(clear_preflight=Mock())
        with patch.object(proxy, "local_tela", fake), patch.object(proxy, "tela_pool", pool):
            await proxy._managed_tela_boot_start()
        fake.start.assert_called_once_with()
        pool.clear_preflight.assert_called_once()

        fake = SimpleNamespace(
            enabled=True,
            snapshot=Mock(return_value={"pid": 77, "state": "ready"}),
            start=Mock(),
        )
        pool = SimpleNamespace(clear_preflight=Mock())
        with patch.object(proxy, "local_tela", fake), patch.object(proxy, "tela_pool", pool):
            await proxy._managed_tela_boot_start()
        fake.start.assert_not_called()
        pool.clear_preflight.assert_not_called()

        fake = SimpleNamespace(
            enabled=False,
            snapshot=Mock(return_value={"pid": None, "state": "stopped"}),
            start=Mock(),
        )
        pool = SimpleNamespace(clear_preflight=Mock())
        with patch.object(proxy, "local_tela", fake), patch.object(proxy, "tela_pool", pool):
            await proxy._managed_tela_boot_start()
        fake.start.assert_not_called()
        fake.snapshot.assert_not_called()

        fake = SimpleNamespace(
            enabled=True,
            snapshot=Mock(return_value={"pid": None, "state": "stopped"}),
            start=Mock(side_effect=proxy.tela_service.TelaServiceError("boom")),
        )
        pool = SimpleNamespace(clear_preflight=Mock())
        with patch.object(proxy, "local_tela", fake), patch.object(proxy, "tela_pool", pool):
            await proxy._managed_tela_boot_start()
        fake.start.assert_called_once_with()
        pool.clear_preflight.assert_not_called()

    async def test_managed_tela_tick_idle_stop_and_resident_restart(self) -> None:
        fake = SimpleNamespace(
            managed=True,
            enabled=True,
            mode="on_demand",
            wanted=False,
            snapshot=Mock(return_value={"pid": 77, "state": "ready"}),
            studio_running=Mock(return_value=False),
            touch=Mock(),
            idle_expired=Mock(return_value=True),
            stop=Mock(),
            start=Mock(),
        )
        pool = SimpleNamespace(active_counts=lambda: {"node": 0}, clear_preflight=Mock())
        with patch.object(proxy, "local_tela", fake), patch.object(proxy, "tela_pool", pool):
            await proxy._managed_tela_tick()
        fake.idle_expired.assert_called_once_with(active_tasks=0)
        fake.stop.assert_called_once_with()
        pool.clear_preflight.assert_called_once()

        fake = SimpleNamespace(
            managed=True,
            enabled=True,
            mode="resident",
            wanted=True,
            snapshot=Mock(return_value={"pid": None, "state": "stopped"}),
            studio_running=Mock(return_value=False),
            touch=Mock(),
            idle_expired=Mock(return_value=False),
            stop=Mock(),
            start=Mock(),
        )
        pool = SimpleNamespace(active_counts=lambda: {"node": 0}, clear_preflight=Mock())
        with patch.object(proxy, "local_tela", fake), patch.object(proxy, "tela_pool", pool):
            await proxy._managed_tela_tick()
        fake.start.assert_called_once_with()
        pool.clear_preflight.assert_called_once()

        fake = SimpleNamespace(
            managed=True,
            enabled=True,
            mode="resident",
            wanted=True,
            snapshot=Mock(return_value={"pid": 77, "state": "ready"}),
            studio_running=Mock(return_value=True),
            touch=Mock(),
            idle_expired=Mock(return_value=False),
            stop=Mock(),
            start=Mock(),
            note_studio_conflict=Mock(),
        )
        pool = SimpleNamespace(active_counts=lambda: {"node": 0}, clear_preflight=Mock())
        with patch.object(proxy, "local_tela", fake), patch.object(proxy, "tela_pool", pool):
            await proxy._managed_tela_tick()
        fake.stop.assert_called_once()
        self.assertEqual(fake.stop.call_args.kwargs["next_state"], "conflict")
        fake.start.assert_not_called()

    def spec_for_scheduler(
        self, reference_capacity: int = 1, audio_capacity: int | None = None
    ):
        original = proxy.manager.spec_for

        def spec_for(kind: str, mode: str, payload: dict):
            validation_payload = payload
            if (
                kind == "video"
                and audio_capacity is not None
                and payload.get("reference_audios")
            ):
                # 基础夹具的视频模板没有音频节点；这里按生产 R2V 配置补上校验能力。
                validation_payload = {**payload, "reference_audios": []}
            lookup_mode = "default" if kind == "image" and mode == "panorama" else mode
            spec = original(kind, lookup_mode, validation_payload)
            if kind == "image":
                bindings = dict(spec.get("bindings", {}))
                if reference_capacity != 1:
                    bindings["reference_images"] = [
                        f"2.inputs.reference_{index}"
                        for index in range(reference_capacity)
                    ]
                return {
                    **spec,
                    "bindings": bindings,
                    "ratio_dimensions": {
                        "default_megapixels": 1,
                        "width_binding": "1.inputs.width",
                        "height_binding": "1.inputs.height",
                    },
                    "_mode": lookup_mode,
                }
            if kind == "video":
                bindings = dict(spec.get("bindings", {}))
                bindings.setdefault("seed", "3.inputs.seed")
                result = {**spec, "fps": spec.get("fps", 24), "bindings": bindings}
                if audio_capacity is not None:
                    result["max_reference_audios"] = audio_capacity
                    bindings["reference_audios"] = [
                        f"147.inputs.audio_{index}"
                        for index in range(audio_capacity)
                    ]
                return result
            return spec

        return patch.object(proxy.manager, "spec_for", side_effect=spec_for)

    async def schedule(
        self,
        payload: dict,
        background: BackgroundTasks | None = None,
        *,
        kind: str = "image",
        provider: str = "minimax",
        workflow_provider: str | None = None,
    ):
        background = background or BackgroundTasks()
        result = proxy.schedule_generation(
            kind,
            provider,
            payload,
            background,
            workflow_provider=workflow_provider,
        )
        self.assertIsInstance(result, dict)
        self.assertIn("task_id", result)
        return result, background

    @staticmethod
    def video_payload(**overrides) -> dict:
        payload = {
            "prompt": "一只猫在窗边转身",
            "model": "minimax-h3",
            "duration": 6,
            "resolution": "2K",
            "ratio": "16:9",
            "generate_audio": True,
            "seed": 7,
        }
        payload.update(overrides)
        return payload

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
        self.assertEqual(proxy.store.task_executor(task.id), "comfyui")

    async def test_idle_comfyui_prefers_comfyui_over_idle_tela(self) -> None:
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
        self.assertEqual(proxy.store.task_executor(task.id), "comfyui")
        self.assertEqual(FakeTelaClient.clients, [])
        self.assertEqual(FakeTelaClient.generate_calls, [])
        self.assertEqual(len(FakeComfyUIClient.submit_calls), 1)

    async def test_all_comfyui_busy_and_tela_disabled_fails_task_without_cloud(self) -> None:
        self.occupy_comfyui()
        with (
            self.spec_for_scheduler(),
            patch("proxy.ComfyUIClient", FakeComfyUIClient),
            patch("proxy.tela.TelaClient", FakeTelaClient),
        ):
            result, background = await self.schedule({"prompt": "cat"})
            await background()

        task = proxy.store.get(result["task_id"])
        self.assertEqual(task.status, "failed")
        self.assertIn("本地无可用执行器", task.error)
        self.assertEqual(FakeComfyUIClient.submit_calls, [])
        self.assertEqual(FakeTelaClient.clients, [])

    async def test_all_comfyui_busy_and_tela_busy_fails_task_without_queue(self) -> None:
        self.occupy_comfyui()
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
        self.assertEqual(task.status, "failed")
        self.assertIn("本地无可用执行器", task.error)
        self.assertEqual(FakeComfyUIClient.submit_calls, [])
        self.assertEqual(FakeTelaClient.clients, [])
        self.assertEqual(proxy.tela_pool.active_counts()["http://tela.test"], 1)

    async def test_dedicated_workflow_fails_when_all_comfyui_busy(self) -> None:
        self.occupy_comfyui()
        with (
            self.spec_for_scheduler(),
            patch.object(proxy, "multi_shot_local_enabled", return_value=True),
            patch("proxy.ComfyUIClient", FakeComfyUIClient),
            patch("proxy.tela.TelaClient", FakeTelaClient),
        ):
            self.enable_tela()
            request = self.json_request({
                "inputs": {
                    "image_url": "https://example.test/room.png",
                    "horizontal_angle": 0,
                    "vertical_angle": 0,
                    "zoom": 5,
                }
            })
            background = BackgroundTasks()
            response = await proxy.run_vibe_dag(
                proxy.design_vibe.DAG_ID, request, background
            )
            self.assertEqual(response.status_code, 200)
            run_id = json.loads(response.body)["data"]["run_id"]
            await background()

        task = proxy.store.get(run_id)
        self.assertEqual(task.status, "failed")
        self.assertIn("本地无可用执行器", task.error)
        self.assertEqual(FakeTelaClient.clients, [])
        self.assertEqual(FakeTelaClient.edit_calls, [])
        self.assertEqual(FakeComfyUIClient.submit_calls, [])

    async def test_success_persists_tela_executor_without_changing_task_identity(self) -> None:
        payload = {"prompt": "cat", "ratio": "1:1", "seed": 0}
        with (
            self.spec_for_scheduler(),
            patch("proxy.ComfyUIClient", FakeComfyUIClient),
            patch("proxy.tela.TelaClient", FakeTelaClient),
        ):
            self.enable_tela()
            self.occupy_comfyui()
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
        self.assertEqual(task.executor, "tela")
        self.assertEqual(task.service, "image.t2i")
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

    @staticmethod
    def panorama_payload() -> dict:
        return {
            "prompt": (
                "Generate a 360-degree equirectangular panorama with seamless "
                "left and right edges."
            ),
            "model": "gpt-image-2",
            "size": "2880x1440",
            "target_width": 2880,
            "target_height": 1440,
            "n": 1,
        }

    async def test_panorama_uses_comfyui_when_it_has_an_idle_instance(self) -> None:
        with (
            self.spec_for_scheduler(),
            patch("proxy.ComfyUIClient", FakeComfyUIClient),
            patch("proxy.tela.TelaClient", FakeTelaClient),
        ):
            self.enable_tela()
            result, background = await self.schedule(
                self.panorama_payload(),
                provider="openai",
                workflow_provider="panorama",
            )
            await background()

        task = proxy.store.get(result["task_id"])
        self.assertEqual(task.status, "success")
        self.assertEqual(proxy.store.task_executor(task.id), "comfyui")
        self.assertEqual(FakeTelaClient.clients, [])
        self.assertEqual(len(FakeComfyUIClient.submit_calls), 1)

    async def test_panorama_uses_idle_tela_when_all_comfyui_instances_are_active(self) -> None:
        for url in proxy.comfy_pool.urls:
            proxy.comfy_pool.acquire(url)
        with (
            self.spec_for_scheduler(),
            patch("proxy.ComfyUIClient", FakeComfyUIClient),
            patch("proxy.tela.TelaClient", FakeTelaClient),
            patch(
                "proxy.blend_panorama_seam_bytes",
                side_effect=lambda data: data,
            ) as blend,
        ):
            self.enable_tela()
            result, background = await self.schedule(
                self.panorama_payload(),
                provider="openai",
                workflow_provider="panorama",
            )
            await background()

        task = proxy.store.get(result["task_id"])
        self.assertEqual(task.status, "success")
        self.assertEqual(proxy.store.task_executor(task.id), "tela")
        self.assertEqual(task.instance_url, "http://tela.test")
        self.assertEqual(FakeComfyUIClient.submit_calls, [])
        self.assertEqual(
            (
                FakeTelaClient.generate_calls[0]["width"],
                FakeTelaClient.generate_calls[0]["height"],
            ),
            (2880, 1440),
        )
        blend.assert_called_once_with(b"tela-generated-content")
        self.assertEqual(proxy.tela_pool.active_counts()["http://tela.test"], 0)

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
            self.enable_tela()
            self.occupy_comfyui()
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

    async def test_edit_video_and_r2v_fall_back_to_client_default_models(self) -> None:
        payload = {
            "prompt": "edit these images",
            "reference_images": [
                "https://example.test/first.png",
                "https://example.test/second.png",
            ],
            "ratio": "16:9",
            "resolution": "1K",
            "seed": 0,
        }
        with (
            self.spec_for_scheduler(audio_capacity=3),
            patch("proxy.ComfyUIClient", FakeComfyUIClient),
            patch("proxy.tela.TelaClient", FakeTelaClient),
        ):
            self.enable_tela(model=None)
            self.occupy_comfyui()
            result, background = await self.schedule(payload)
            await background()
            self.release_comfyui()
            video_result, background = await self.schedule(
                self.video_payload(), kind="video", provider="minimax_v3"
            )
            await background()
            r2v_result, background = await self.schedule(
                self.video_payload(
                    reference_images=["https://example.test/ref-a.png"],
                    reference_audios=["https://example.test/ref-audio.mp3"],
                ),
                kind="video",
                provider="minimax_v3",
            )
            await background()

        self.assertEqual(proxy.store.get(result["task_id"]).status, "success")
        self.assertEqual(proxy.store.get(video_result["task_id"]).status, "success")
        self.assertEqual(proxy.store.get(r2v_result["task_id"]).status, "success")
        self.assertEqual(
            FakeTelaClient.edit_calls[0]["body"]["model"], tela.DEFAULT_TELA_MODEL
        )
        self.assertEqual(len(FakeTelaClient.create_video_calls), 2)
        self.assertEqual(
            FakeTelaClient.create_video_calls[0]["body"]["model"],
            tela.DEFAULT_TELA_VIDEO_MODEL,
        )
        self.assertEqual(
            FakeTelaClient.create_video_calls[1]["body"]["model"],
            tela.DEFAULT_TELA_VIDEO_REF_MODEL,
        )
        self.assertEqual(
            FakeTelaClient.preflight_calls, ["image", "video", "video_ref"]
        )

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
            self.enable_tela(enabled=False)
            result, background = await self.schedule(payload)
            await background()

        task = proxy.store.get(result["task_id"])
        self.assertEqual(task.status, "success")
        self.assertEqual(proxy.store.task_executor(task.id), "comfyui")
        self.assertEqual(FakeTelaClient.clients, [])
        self.assertEqual(FakeTelaClient.edit_calls, [])
        self.assertEqual(FakeComfyUIClient.fetch_image_calls, [])
        self.assertEqual(len(FakeComfyUIClient.submit_calls), 1)

    async def test_nano_outpaint_h3_fallback_uses_tela_edit_while_qwen_branch_stays_comfyui(self) -> None:
        prompt = "fixed outpaint prompt"
        fallback = {
            "prompt": prompt,
            "model_name": "nano_banana_2",
            "image_paths": ["https://example.test/canvas.png"],
            "aspect_ratio": "16:9",
            "resolution": "2K",
        }
        with (
            self.spec_for_scheduler(),
            patch("proxy.ComfyUIClient", FakeComfyUIClient),
            patch("proxy.tela.TelaClient", FakeTelaClient),
        ):
            self.enable_tela()
            self.occupy_comfyui()
            result, background = await self.schedule(
                fallback, provider="nano_banana", workflow_provider=None
            )
            await background()

        task = proxy.store.get(result["task_id"])
        self.assertEqual(task.status, "success")
        self.assertEqual(proxy.store.task_executor(task.id), "tela")
        self.assertEqual(FakeComfyUIClient.submit_calls, [])
        self.assertEqual(len(FakeTelaClient.edit_calls), 1)
        body = FakeTelaClient.edit_calls[0]["body"]
        self.assertEqual(body["model"], "h3-image")
        self.assertEqual(body["prompt"], prompt)
        self.assertEqual(len(body["images"]), 1)

        FakeTelaClient.reset()
        FakeComfyUIClient.submit_calls.clear()
        multi = {
            **fallback,
            "org_input": "https://example.test/original.png",
            "image_paths": [
                "https://example.test/first.png",
                "https://example.test/second.png",
            ],
        }
        with (
            self.spec_for_scheduler(reference_capacity=2),
            patch("proxy.ComfyUIClient", FakeComfyUIClient),
            patch("proxy.tela.TelaClient", FakeTelaClient),
        ):
            self.enable_tela()
            result, background = await self.schedule(
                multi, provider="nano_banana", workflow_provider=None
            )
            await background()

        task = proxy.store.get(result["task_id"])
        self.assertEqual(task.status, "success")
        self.assertEqual(proxy.store.task_executor(task.id), "tela")
        self.assertEqual(len(FakeTelaClient.edit_calls), 1)
        self.assertEqual(len(FakeTelaClient.edit_calls[0]["body"]["images"]), 2)
        self.assertEqual(FakeComfyUIClient.submit_calls, [])

        FakeTelaClient.reset()
        qwen_branch = {
            **fallback,
            "org_input": "https://example.test/original.png",
        }
        with (
            self.spec_for_scheduler(),
            patch("proxy.ComfyUIClient", FakeComfyUIClient),
            patch("proxy.tela.TelaClient", FakeTelaClient),
        ):
            self.enable_tela()
            result, background = await self.schedule(
                qwen_branch,
                provider="nano_banana",
                workflow_provider="nano_outpaint",
            )
            await background()

        self.assertEqual(FakeTelaClient.clients, [])
        self.assertEqual(FakeTelaClient.edit_calls, [])
        qwen_task = proxy.store.get(result["task_id"])
        self.assertEqual(qwen_task.status, "failed")
        self.assertIn("本地无可用执行器", qwen_task.error)
        self.assertEqual(FakeComfyUIClient.submit_calls, [])

    async def test_multi_shot_prefers_qwen_workflow_on_idle_comfyui(self) -> None:
        modes: list[str] = []
        original_ensure = proxy.preflight.ensure

        async def ensure(base_url: str, kind: str, spec: dict) -> None:
            modes.append(str(spec.get("_mode")))
            await original_ensure(base_url, kind, spec)

        with (
            self.spec_for_scheduler(),
            patch.object(proxy, "multi_shot_local_enabled", return_value=True),
            patch.object(proxy.preflight, "ensure", side_effect=ensure),
            patch("proxy.ComfyUIClient", FakeComfyUIClient),
            patch("proxy.tela.TelaClient", FakeTelaClient),
        ):
            self.enable_tela()
            request = self.json_request({
                "inputs": {
                    "image_url": "https://example.test/room.png",
                    "horizontal_angle": 0,
                    "vertical_angle": 0,
                    "zoom": 5,
                }
            })
            background = BackgroundTasks()
            response = await proxy.run_vibe_dag(
                proxy.design_vibe.DAG_ID, request, background
            )
            self.assertEqual(response.status_code, 200)
            run_id = json.loads(response.body)["data"]["run_id"]
            await background()

        task = proxy.store.get(run_id)
        self.assertEqual(task.status, "success")
        self.assertEqual(task.vibe_dag_id, proxy.design_vibe.DAG_ID)
        self.assertEqual(proxy.store.task_executor(task.id), "comfyui")
        self.assertEqual(FakeTelaClient.clients, [])
        self.assertEqual(len(FakeComfyUIClient.submit_calls), 1)
        self.assertEqual(modes, ["multi_shot_qwen"])

    async def test_multi_shot_qwen_preflight_failure_falls_back_to_comfyui_h3(self) -> None:
        modes: list[str] = []

        async def ensure(base_url: str, kind: str, spec: dict) -> None:
            mode = str(spec.get("_mode"))
            modes.append(mode)
            if mode == "multi_shot_qwen":
                raise proxy.ComfyUIError("Qwen 多角度模型未安装")

        with (
            self.spec_for_scheduler(),
            patch.object(proxy, "multi_shot_local_enabled", return_value=True),
            patch.object(proxy.preflight, "ensure", side_effect=ensure),
            patch("proxy.ComfyUIClient", FakeComfyUIClient),
            patch("proxy.tela.TelaClient", FakeTelaClient),
        ):
            self.enable_tela()
            request = self.json_request({
                "inputs": {
                    "image_url": "https://example.test/room.png",
                    "horizontal_angle": 90,
                    "vertical_angle": 45,
                    "zoom": 10,
                }
            })
            background = BackgroundTasks()
            response = await proxy.run_vibe_dag(
                proxy.design_vibe.DAG_ID, request, background
            )
            self.assertEqual(response.status_code, 200)
            run_id = json.loads(response.body)["data"]["run_id"]
            await background()

        task = proxy.store.get(run_id)
        self.assertEqual(task.status, "success", task.error)
        self.assertEqual(proxy.store.task_executor(task.id), "comfyui")
        self.assertEqual(FakeTelaClient.edit_calls, [])
        self.assertEqual(len(FakeComfyUIClient.submit_calls), 1)
        self.assertEqual(modes.count("multi_shot_qwen"), 2)
        self.assertEqual(modes[-1], "minimax")

    async def test_multi_shot_h3_fallback_uses_tela_when_comfyui_h3_preflight_fails(self) -> None:
        async def ensure(base_url: str, kind: str, spec: dict) -> None:
            raise proxy.ComfyUIError("所有模型均未安装")

        with (
            self.spec_for_scheduler(),
            patch.object(proxy, "multi_shot_local_enabled", return_value=True),
            patch.object(proxy.preflight, "ensure", side_effect=ensure),
            patch("proxy.ComfyUIClient", FakeComfyUIClient),
            patch("proxy.tela.TelaClient", FakeTelaClient),
        ):
            self.enable_tela()
            request = self.json_request({
                "inputs": {
                    "image_url": "https://example.test/room.png",
                    "horizontal_angle": 90,
                    "vertical_angle": 45,
                    "zoom": 10,
                }
            })
            background = BackgroundTasks()
            response = await proxy.run_vibe_dag(
                proxy.design_vibe.DAG_ID, request, background
            )
            self.assertEqual(response.status_code, 200)
            run_id = json.loads(response.body)["data"]["run_id"]
            await background()

        task = proxy.store.get(run_id)
        self.assertEqual(task.status, "success", task.error)
        self.assertEqual(proxy.store.task_executor(task.id), "tela")
        self.assertEqual(FakeComfyUIClient.submit_calls, [])
        self.assertEqual(len(FakeTelaClient.edit_calls), 1)
        body = FakeTelaClient.edit_calls[0]["body"]
        self.assertEqual(body["model"], "h3-image")
        self.assertEqual(
            body["prompt"], "right side view high-angle shot close-up"
        )
        self.assertNotIn("<sks>", body["prompt"])
        self.assertEqual(len(body["images"]), 1)
        self.assertNotIn("size", body)

    async def test_relight_prefers_qwen_on_idle_comfyui_and_reference_uses_h3_tela(self) -> None:
        light = json.dumps(
            {
                "lightType": "spotlight",
                "lightness": "8.0",
                "azimuth": "90",
                "elevation": "45",
                "kelvin": "3200",
            }
        )
        source = "https://example.test/room.png"
        reference = "https://example.test/light-setup.png"
        modes: list[str] = []
        original_ensure = proxy.preflight.ensure

        async def ensure(base_url: str, kind: str, spec: dict) -> None:
            modes.append(str(spec.get("_mode")))
            await original_ensure(base_url, kind, spec)

        with (
            self.spec_for_scheduler(),
            patch.object(proxy, "relight_local_enabled", return_value=True),
            patch.object(proxy.preflight, "ensure", side_effect=ensure),
            patch("proxy.ComfyUIClient", FakeComfyUIClient),
            patch("proxy.tela.TelaClient", FakeTelaClient),
        ):
            self.enable_tela()
            request = self.json_request(
                {"inputs": {"input_img": source, "light1": light}}
            )
            background = BackgroundTasks()
            response = await proxy.run_vibe_dag(
                proxy.design_vibe.RELIGHT_DAG_ID, request, background
            )
            self.assertEqual(response.status_code, 200)
            run_id = json.loads(response.body)["data"]["run_id"]
            await background()

        task = proxy.store.get(run_id)
        self.assertEqual(task.status, "success")
        self.assertEqual(task.vibe_dag_id, proxy.design_vibe.RELIGHT_DAG_ID)
        self.assertEqual(proxy.store.task_executor(task.id), "comfyui")
        self.assertEqual(FakeTelaClient.clients, [])
        self.assertEqual(len(FakeComfyUIClient.submit_calls), 1)
        self.assertEqual(modes, ["relight_qwen2509"])

        FakeTelaClient.reset()
        FakeComfyUIClient.reset()
        self.occupy_comfyui()
        with (
            self.spec_for_scheduler(reference_capacity=2),
            patch.object(proxy, "relight_local_enabled", return_value=True),
            patch("proxy.ComfyUIClient", FakeComfyUIClient),
            patch("proxy.tela.TelaClient", FakeTelaClient),
        ):
            self.enable_tela()
            request = self.json_request(
                {
                    "inputs": {
                        "input_img": source,
                        "reference_img": reference,
                        "light1": light,
                    }
                }
            )
            background = BackgroundTasks()
            response = await proxy.run_vibe_dag(
                proxy.design_vibe.RELIGHT_DAG_ID, request, background
            )
            self.assertEqual(response.status_code, 200)
            fallback_run_id = json.loads(response.body)["data"]["run_id"]
            await background()

        fallback_task = proxy.store.get(fallback_run_id)
        self.assertEqual(fallback_task.status, "success")
        self.assertEqual(fallback_task.vibe_dag_id, proxy.design_vibe.RELIGHT_DAG_ID)
        self.assertEqual(proxy.store.task_executor(fallback_task.id), "tela")
        self.assertEqual(FakeComfyUIClient.submit_calls, [])
        self.assertEqual(
            FakeComfyUIClient.fetch_image_calls, [source, reference]
        )
        self.assertEqual(len(FakeTelaClient.edit_calls), 1)
        fallback_body = FakeTelaClient.edit_calls[0]["body"]
        self.assertNotIn(
            proxy.design_vibe.RELIGHT_QWEN_TRIGGER, fallback_body["prompt"]
        )
        self.assertIn("<Picture 2>", fallback_body["prompt"])
        self.assertEqual(len(fallback_body["images"]), 2)

    async def test_relight_qwen_preflight_failure_falls_back_to_comfyui_h3(self) -> None:
        light = json.dumps(
            {
                "lightType": "spotlight",
                "lightness": "8.0",
                "azimuth": "90",
                "elevation": "45",
                "kelvin": "3200",
            }
        )
        source = "https://example.test/room.png"
        modes: list[str] = []

        async def ensure(base_url: str, kind: str, spec: dict) -> None:
            mode = str(spec.get("_mode"))
            modes.append(mode)
            if mode == "relight_qwen2509":
                raise proxy.ComfyUIError("Qwen-2509 模型未安装")

        with (
            self.spec_for_scheduler(),
            patch.object(proxy, "relight_local_enabled", return_value=True),
            patch.object(proxy.preflight, "ensure", side_effect=ensure),
            patch("proxy.ComfyUIClient", FakeComfyUIClient),
            patch("proxy.tela.TelaClient", FakeTelaClient),
        ):
            self.enable_tela()
            request = self.json_request(
                {"inputs": {"input_img": source, "light1": light}}
            )
            background = BackgroundTasks()
            response = await proxy.run_vibe_dag(
                proxy.design_vibe.RELIGHT_DAG_ID, request, background
            )
            self.assertEqual(response.status_code, 200)
            run_id = json.loads(response.body)["data"]["run_id"]
            await background()

        task = proxy.store.get(run_id)
        self.assertEqual(task.status, "success", task.error)
        self.assertEqual(proxy.store.task_executor(task.id), "comfyui")
        self.assertEqual(FakeTelaClient.edit_calls, [])
        self.assertEqual(len(FakeComfyUIClient.submit_calls), 1)
        self.assertEqual(modes.count("relight_qwen2509"), 2)
        self.assertEqual(modes[-1], "minimax")

    async def test_edit_reference_preparation_failure_fails_task_without_fallback(self) -> None:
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
            self.enable_tela()
            self.occupy_comfyui()
            result, background = await self.schedule(payload)
            await background()

        task = proxy.store.get(result["task_id"])
        self.assertEqual(task.status, "failed")
        self.assertIn("本地无可用执行器", task.error)
        self.assertEqual(FakeTelaClient.edit_calls, [])
        self.assertEqual(FakeComfyUIClient.submit_calls, [])
        self.assertEqual(proxy.tela_pool.active_counts()["http://tela.test"], 0)

    async def test_edit_preparation_reads_http_https_and_data_urls(self) -> None:
        requested: list[tuple[str, str]] = []
        contents = {
            "/http.png": (b"http-reference", "image/png"),
            "/https.jpg": (b"https-reference", "image/jpeg"),
        }

        async def handler(request: httpx.Request) -> httpx.Response:
            requested.append((request.url.scheme, request.url.path))
            content, media_type = contents[request.url.path]
            return httpx.Response(200, content=content, headers={"content-type": media_type})

        client = await self.download_client(handler, allow_private_inputs=True)
        input_paths = self.track_input_files(client)
        data_bytes = b"data-reference"
        data_url = "data:image/webp;base64," + base64.b64encode(data_bytes).decode("ascii")
        payload = {
            "reference_images": [
                "http://127.0.0.1:8765/http.png",
                "https://127.0.0.1:8765/https.jpg",
                data_url,
            ]
        }
        with patch("proxy.ComfyUIClient", return_value=client):
            images = await proxy._prepare_tela_edit_images(payload)

        self.assertEqual(
            requested,
            [("http", "/http.png"), ("https", "/https.jpg")],
        )
        self.assertEqual(
            images,
            [
                "data:image/png;base64,"
                + base64.b64encode(b"http-reference").decode("ascii"),
                "data:image/jpeg;base64,"
                + base64.b64encode(b"https-reference").decode("ascii"),
                data_url,
            ],
        )
        self.assertEqual(len(input_paths), 3)
        self.assertFalse(any(path.exists() for path in input_paths))

    async def test_edit_reference_total_size_limit_fails_task_without_fallback(self) -> None:
        payload = {
            "prompt": "edit cat",
            "reference_images": [
                "https://example.test/a.png",
                "https://example.test/b.png",
            ],
        }
        with (
            self.spec_for_scheduler(reference_capacity=2),
            patch("proxy.ComfyUIClient", FakeComfyUIClient),
            patch.object(FakeComfyUIClient, "image_bytes", b"12345"),
            patch("proxy.tela.TelaClient", FakeTelaClient),
            patch("tela.TELA_MAX_EDIT_REFERENCE_BYTES", 8),
        ):
            self.enable_tela()
            self.occupy_comfyui()
            result, background = await self.schedule(payload)
            await background()

        task = proxy.store.get(result["task_id"])
        self.assertEqual(task.status, "failed")
        self.assertIn("本地无可用执行器", task.error)
        self.assertEqual(len(FakeComfyUIClient.fetch_image_calls), 2)
        self.assertEqual(FakeTelaClient.edit_calls, [])
        self.assertEqual(FakeComfyUIClient.submit_calls, [])
        self.assertEqual(proxy.tela_pool.active_counts()["http://tela.test"], 0)

    async def test_edit_body_validation_failure_fails_task_without_fallback(self) -> None:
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
            self.enable_tela()
            self.occupy_comfyui()
            result, background = await self.schedule(payload)
            await background()

        task = proxy.store.get(result["task_id"])
        self.assertEqual(task.status, "failed")
        self.assertIn("本地无可用执行器", task.error)
        self.assertIsNone(proxy.store.task_executor(task.id))
        self.assertEqual(FakeTelaClient.edit_calls, [])
        self.assertEqual(FakeComfyUIClient.submit_calls, [])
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
            self.enable_tela()
            self.occupy_comfyui()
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

    async def test_enhance_prefers_comfyui_when_instance_is_idle(self) -> None:
        payload = {
            "image_url": "https://example.test/input.png",
            "target_width": 2048,
            "target_height": 1024,
        }
        with (
            self.spec_for_scheduler(),
            patch("proxy.ComfyUIClient", FakeComfyUIClient),
            patch("proxy.tela.TelaClient", FakeTelaClient),
        ):
            self.enable_tela()
            result, background = await self.schedule(payload, provider="enhance")
            await background()

        task = proxy.store.get(result["task_id"])
        self.assertEqual(task.status, "success")
        self.assertEqual(proxy.store.task_executor(task.id), "comfyui")
        self.assertEqual(FakeTelaClient.upscale_calls, [])
        self.assertEqual(len(FakeComfyUIClient.submit_calls), 1)

    async def test_enhance_target_size_uses_independent_upscaler_body(self) -> None:
        source = "https://example.test/input.png"
        payload = {
            "image_url": source,
            "target_width": 2048,
            "target_height": 1024,
            "multiple": 4,
        }
        with (
            self.spec_for_scheduler(),
            patch("proxy.ComfyUIClient", FakeComfyUIClient),
            patch("proxy.tela.TelaClient", FakeTelaClient),
        ):
            self.enable_tela()
            self.occupy_comfyui()
            result, background = await self.schedule(payload, provider="enhance")
            await background()

        task = proxy.store.get(result["task_id"])
        self.assertEqual(task.status, "success")
        self.assertEqual(task.provider_task_id, "img-upscale-fake")
        self.assertEqual(proxy.store.task_executor(task.id), "tela")
        self.assertEqual(FakeTelaClient.preflight_calls, ["upscaler"])
        self.assertEqual(FakeTelaClient.generate_calls, [])
        self.assertEqual(FakeTelaClient.edit_calls, [])
        self.assertEqual(len(FakeTelaClient.upscale_calls), 1)
        encoded = base64.b64encode(FakeComfyUIClient.image_bytes).decode("ascii")
        self.assertEqual(
            FakeTelaClient.upscale_calls[0]["body"],
            {
                "images": [f"data:image/png;base64,{encoded}"],
                "upscaler": "seedvr2_3b_int8_convrot.safetensors",
                "size": "2048x1024",
                "response_format": "url",
                "output_format": "png",
            },
        )
        self.assertEqual(FakeComfyUIClient.fetch_image_calls, [source])
        self.assertEqual(FakeComfyUIClient.submit_calls, [])

    async def test_enhance_multiple_and_disabled_switch_are_respected(self) -> None:
        payload = {
            "image_url": "https://example.test/input.png",
            "multiple": 2.5,
        }
        with (
            self.spec_for_scheduler(),
            patch("proxy.ComfyUIClient", FakeComfyUIClient),
            patch("proxy.tela.TelaClient", FakeTelaClient),
        ):
            self.enable_tela()
            self.occupy_comfyui()
            result, background = await self.schedule(payload, provider="enhance")
            await background()

        task = proxy.store.get(result["task_id"])
        self.assertEqual(task.status, "success")
        self.assertEqual(len(FakeTelaClient.upscale_calls), 1)
        self.assertEqual(
            FakeTelaClient.upscale_calls[0]["body"]["upscaler"],
            "seedvr2_3b_int8_convrot.safetensors:x2.5",
        )

    async def test_enhance_failure_after_commit_is_not_retried_on_comfyui(self) -> None:
        FakeTelaClient.upscale_error = tela.TelaSubmissionUnknown("response lost")
        payload = {
            "image_url": "https://example.test/input.png",
            "multiple": 2,
        }
        with (
            self.spec_for_scheduler(),
            patch("proxy.ComfyUIClient", FakeComfyUIClient),
            patch("proxy.tela.TelaClient", FakeTelaClient),
            patch.object(proxy, "_schedule_recovery") as schedule_recovery,
        ):
            self.enable_tela()
            self.occupy_comfyui()
            result, background = await self.schedule(payload, provider="enhance")
            await background()

        task = proxy.store.get(result["task_id"])
        self.assertEqual(task.status, "failed")
        self.assertEqual(proxy.store.task_executor(task.id), "tela")
        self.assertEqual(len(FakeTelaClient.upscale_calls), 1)
        self.assertEqual(FakeComfyUIClient.submit_calls, [])
        schedule_recovery.assert_not_called()

    async def test_storyboard_asgi_uses_production_dag_payload_on_tela(self) -> None:
        from test_storyboard_dag import make_payload

        with (
            self.spec_for_scheduler(),
            patch.object(proxy, "storyboard_local_enabled", return_value=True),
            patch("proxy.ComfyUIClient", FakeComfyUIClient),
            patch("proxy.tela.TelaClient", FakeTelaClient),
        ):
            self.enable_tela()
            self.occupy_comfyui()
            request = self.json_request(
                make_payload(references=["https://assets.test/ref.png"])
            )
            background = BackgroundTasks()
            response = await proxy.run_vibe_dag(
                storyboard.DAG_ID, request, background
            )
            self.assertEqual(response.status_code, 200)
            run_id = json.loads(response.body)["data"]["run_id"]
            await background()
            task = proxy.store.get(run_id)
            self.assertEqual(task.status, "success")
            self.assertEqual(task.vibe_dag_id, storyboard.DAG_ID)
            self.assertEqual(proxy.store.task_executor(task.id), "tela")

        self.assertEqual(FakeTelaClient.generate_calls, [])
        self.assertEqual(len(FakeTelaClient.edit_calls), 1)
        edit_body = FakeTelaClient.edit_calls[0]["body"]
        self.assertIn("一张 2×2 分镜排版图", edit_body["prompt"])
        self.assertEqual(len(edit_body["images"]), 1)
        self.assertEqual(FakeComfyUIClient.submit_calls, [])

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

    async def test_preflight_failure_releases_slot_and_fails_task_without_fallback(self) -> None:
        FakeTelaClient.preflight_error = tela.TelaPreflightError("model missing")
        with (
            self.spec_for_scheduler(),
            patch("proxy.ComfyUIClient", FakeComfyUIClient),
            patch("proxy.tela.TelaClient", FakeTelaClient),
        ):
            self.enable_tela()
            self.occupy_comfyui()
            result, background = await self.schedule({"prompt": "cat"})
            await background()

        task = proxy.store.get(result["task_id"])
        self.assertEqual(task.status, "failed")
        self.assertIn("本地无可用执行器", task.error)
        self.assertIn("model missing", task.error)
        self.assertIsNone(proxy.store.task_executor(task.id))
        self.assertIsNone(task.instance_url)
        self.assertEqual(FakeComfyUIClient.submit_calls, [])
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
        self.assertEqual(proxy.store.task_executor(task.id), "comfyui")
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
            self.occupy_comfyui()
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
            self.occupy_comfyui()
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

    async def test_video_success_polls_downloads_and_returns_design_file(self) -> None:
        with (
            self.spec_for_scheduler(),
            patch("proxy.ComfyUIClient", FakeComfyUIClient),
            patch("proxy.tela.TelaClient", FakeTelaClient),
        ):
            self.enable_tela(
                video_model="minimax-h3-fl2va-int4.safetensors",
            )
            result, background = await self.schedule(
                self.video_payload(), kind="video", provider="minimax_v3"
            )
            await background()

        task_id = result["task_id"]
        task = proxy.store.get(task_id)
        self.assertEqual(task.status, "success")
        self.assertEqual(task.provider_task_id, "vid-fake")
        self.assertEqual(task.instance_url, "http://tela.test")
        self.assertEqual(proxy.store.task_executor(task_id), "tela")
        self.assertEqual(task.executor, "tela")
        self.assertEqual(task.service, "video.t2v")
        self.assertEqual(FakeTelaClient.preflight_calls, ["video"])
        self.assertEqual(
            FakeTelaClient.create_video_calls[0]["body"],
            {
                "model": "minimax-h3-fl2va-int4.safetensors",
                "prompt": "一只猫在窗边转身",
                "size": "1536x864",
                "frames": 144,
                "seed": 7,
                "audio": "generate",
            },
        )
        self.assertEqual(FakeTelaClient.wait_video_calls, ["vid-fake"])
        self.assertEqual(FakeTelaClient.download_video_calls, ["vid-fake"])
        self.assertEqual(FakeTelaClient.delete_video_calls, ["vid-fake"])
        self.assertEqual(FakeComfyUIClient.submit_calls, [])
        self.assertEqual(proxy.tela_pool.active_counts()["http://tela.test"], 0)

        query = await proxy.query_video_task(task_id, None)
        self.assertEqual(query["status"], "success")
        file_id = query["file_id"]
        status, body, _ = await self.asgi_call(
            proxy.app, [b""], f"/__proxy/files/{file_id}", method="GET"
        )
        self.assertEqual(status, 200)
        self.assertEqual(body, b"tela-video-content")
        stored = proxy.store.get_file(file_id)
        self.assertEqual(stored.media_type, "video/mp4")
        self.assertTrue(stored.filename.endswith(".mp4"))

    async def test_video_create_http_error_after_submit_fails_without_fallback_or_recovery(self) -> None:
        FakeTelaClient.video_create_error = tela.TelaError(
            "tela 视频提交失败（HTTP 413）：request payload too large"
        )
        with (
            self.spec_for_scheduler(),
            patch("proxy.ComfyUIClient", FakeComfyUIClient),
            patch("proxy.tela.TelaClient", FakeTelaClient),
            patch.object(proxy, "_schedule_recovery") as schedule_recovery,
        ):
            self.enable_tela(video_model="video-model")
            result, background = await self.schedule(
                self.video_payload(), kind="video", provider="minimax_v3"
            )
            await background()

        task = proxy.store.get(result["task_id"])
        self.assertEqual(task.status, "failed")
        self.assertIn("HTTP 413", task.error)
        self.assertIsNone(task.provider_task_id)
        self.assertEqual(proxy.store.task_executor(task.id), "tela")
        self.assertEqual(len(FakeTelaClient.create_video_calls), 1)
        self.assertEqual(FakeTelaClient.wait_video_calls, [])
        self.assertEqual(FakeTelaClient.download_video_calls, [])
        self.assertEqual(FakeTelaClient.delete_video_calls, [])
        self.assertEqual(FakeComfyUIClient.submit_calls, [])
        schedule_recovery.assert_not_called()
        self.assertEqual(proxy.tela_pool.active_counts()["http://tela.test"], 0)

    async def test_video_download_failure_fails_without_fallback_or_delete(self) -> None:
        FakeTelaClient.video_download_error = tela.TelaError("tela 视频下载失败")
        with (
            self.spec_for_scheduler(),
            patch("proxy.ComfyUIClient", FakeComfyUIClient),
            patch("proxy.tela.TelaClient", FakeTelaClient),
            patch.object(proxy, "_schedule_recovery") as schedule_recovery,
        ):
            self.enable_tela(video_model="video-model")
            result, background = await self.schedule(
                self.video_payload(), kind="video", provider="minimax_v3"
            )
            await background()

        task = proxy.store.get(result["task_id"])
        self.assertEqual(task.status, "failed")
        self.assertIn("视频下载失败", task.error)
        self.assertEqual(task.provider_task_id, "vid-fake")
        self.assertEqual(proxy.store.task_executor(task.id), "tela")
        self.assertEqual(FakeTelaClient.wait_video_calls, ["vid-fake"])
        self.assertEqual(FakeTelaClient.download_video_calls, ["vid-fake"])
        self.assertEqual(FakeTelaClient.delete_video_calls, [])
        self.assertEqual(FakeComfyUIClient.submit_calls, [])
        schedule_recovery.assert_not_called()
        self.assertEqual(proxy.tela_pool.active_counts()["http://tela.test"], 0)

    async def test_video_delete_failure_keeps_completed_task(self) -> None:
        FakeTelaClient.video_delete_error = tela.TelaError("tela 视频删除失败（HTTP 500）")
        with (
            self.spec_for_scheduler(),
            patch("proxy.ComfyUIClient", FakeComfyUIClient),
            patch("proxy.tela.TelaClient", FakeTelaClient),
        ):
            self.enable_tela(video_model="video-model")
            result, background = await self.schedule(
                self.video_payload(), kind="video", provider="minimax_v3"
            )
            await background()

        task = proxy.store.get(result["task_id"])
        self.assertEqual(task.status, "success")
        self.assertEqual(task.provider_task_id, "vid-fake")
        self.assertEqual(FakeTelaClient.download_video_calls, ["vid-fake"])
        self.assertEqual(FakeTelaClient.delete_video_calls, ["vid-fake"])
        self.assertEqual(proxy.tela_pool.active_counts()["http://tela.test"], 0)

    async def test_video_first_and_last_frames_are_sent_as_data_uris(self) -> None:
        first = "https://example.test/first.png"
        last = "https://example.test/last.png"
        with (
            self.spec_for_scheduler(),
            patch("proxy.ComfyUIClient", FakeComfyUIClient),
            patch("proxy.tela.TelaClient", FakeTelaClient),
        ):
            self.enable_tela(video_model="video-model")
            result, background = await self.schedule(
                self.video_payload(
                    first_frame_image=first,
                    last_frame_image=last,
                ),
                kind="video",
                provider="minimax_v3",
            )
            await background()

        task = proxy.store.get(result["task_id"])
        self.assertEqual(task.status, "success")
        body = FakeTelaClient.create_video_calls[0]["body"]
        encoded = base64.b64encode(FakeComfyUIClient.image_bytes).decode("ascii")
        self.assertEqual(body["first_frame"], f"data:image/png;base64,{encoded}")
        self.assertEqual(body["last_frame"], f"data:image/png;base64,{encoded}")
        self.assertNotIn("refs", body)
        self.assertEqual(FakeComfyUIClient.fetch_image_calls, [first, last])
        self.assertEqual(FakeTelaClient.preflight_calls, ["video"])
        self.assertEqual(FakeComfyUIClient.submit_calls, [])

    async def test_video_r2v_images_and_audio_keep_type_order_in_refs(self) -> None:
        images = [
            "https://example.test/ref-a.png",
            "https://example.test/ref-b.png",
        ]
        audios = ["https://example.test/ref-audio.mp3"]
        with (
            self.spec_for_scheduler(audio_capacity=3),
            patch("proxy.ComfyUIClient", FakeComfyUIClient),
            patch("proxy.tela.TelaClient", FakeTelaClient),
        ):
            self.enable_tela(
                video_model="fl-model",
                video_ref_model="ref-model",
            )
            result, background = await self.schedule(
                self.video_payload(
                    reference_images=images,
                    reference_audios=audios,
                ),
                kind="video",
                provider="minimax_v3",
            )
            await background()

        task = proxy.store.get(result["task_id"])
        self.assertEqual(task.status, "success")
        body = FakeTelaClient.create_video_calls[0]["body"]
        image_data = base64.b64encode(FakeComfyUIClient.image_bytes).decode("ascii")
        audio_data = b"fake-audio-content"
        audio_encoded = base64.b64encode(audio_data).decode("ascii")
        self.assertEqual(body["model"], "ref-model")
        self.assertEqual(
            body["refs"],
            [f"data:image/png;base64,{image_data}"] * 2
            + [f"data:audio/mpeg;base64,{audio_encoded}"],
        )
        self.assertNotIn("first_frame", body)
        self.assertNotIn("last_frame", body)
        self.assertEqual(FakeComfyUIClient.fetch_image_calls, images)
        self.assertEqual(FakeComfyUIClient.fetch_audio_calls, audios)
        self.assertEqual(FakeTelaClient.preflight_calls, ["video_ref"])
        self.assertEqual(FakeComfyUIClient.submit_calls, [])

    async def test_unsupported_reference_audio_format_falls_back_to_comfyui(self) -> None:
        FakeComfyUIClient.audio_media_type = "audio/mp4"
        with (
            self.spec_for_scheduler(audio_capacity=3),
            patch("proxy.manager.render", new=AsyncMock(return_value={"prompt": {}})),
            patch("proxy.ComfyUIClient", FakeComfyUIClient),
            patch("proxy.tela.TelaClient", FakeTelaClient),
        ):
            self.enable_tela(
                video_model="fl-model",
                video_ref_model="ref-model",
            )
            result, background = await self.schedule(
                self.video_payload(
                    reference_images=["https://example.test/ref.png"],
                    reference_audios=["https://example.test/ref.m4a"],
                ),
                kind="video",
                provider="minimax_v3",
            )
            await background()

        task = proxy.store.get(result["task_id"])
        self.assertEqual(task.status, "success")
        self.assertEqual(FakeTelaClient.create_video_calls, [])
        self.assertEqual(len(FakeComfyUIClient.submit_calls), 1)

    async def test_unsupported_video_modes_or_parameters_fall_back_to_comfyui(self) -> None:
        for overrides in (
            {
                "reference_images": [
                    "https://example.test/a.png",
                    "https://example.test/b.png",
                    "https://example.test/c.png",
                    "https://example.test/d.png",
                ]
            },
            {"reference_videos": ["https://example.test/reference.mp4"]},
            {"generate_audio": "invalid"},
            {"ratio": "adaptive"},
        ):
            with (
                self.subTest(overrides=overrides),
                self.spec_for_scheduler(),
                patch(
                    "proxy.manager.render",
                    new=AsyncMock(return_value={"prompt": {}}),
                ),
                patch("proxy.ComfyUIClient", FakeComfyUIClient),
                patch("proxy.tela.TelaClient", FakeTelaClient),
            ):
                self.enable_tela(video_model="video-model")
                result, background = await self.schedule(
                    self.video_payload(**overrides),
                    kind="video",
                    provider="minimax_v3",
                )
                await background()

            task = proxy.store.get(result["task_id"])
            self.assertEqual(task.status, "success")
            self.assertEqual(FakeTelaClient.create_video_calls, [])
            self.assertEqual(proxy.store.task_executor(task.id), "comfyui")
            self.assertEqual(len(FakeComfyUIClient.submit_calls), 1)
            FakeComfyUIClient.submit_calls.clear()

    async def test_video_wait_unknown_is_recovered_by_provider_id_after_disable(self) -> None:
        FakeTelaClient.video_wait_error = tela.TelaSubmissionUnknown("poll timeout")
        with (
            self.spec_for_scheduler(),
            patch("proxy.ComfyUIClient", FakeComfyUIClient),
            patch("proxy.tela.TelaClient", FakeTelaClient),
            patch.object(proxy, "_schedule_recovery") as schedule_recovery,
        ):
            self.enable_tela(video_model="video-model")
            result, background = await self.schedule(
                self.video_payload(), kind="video", provider="minimax_v3"
            )
            await background()

        task_id = result["task_id"]
        unknown = proxy.store.get(task_id)
        self.assertEqual(unknown.status, "unknown")
        self.assertEqual(unknown.provider_task_id, "vid-fake")
        self.assertIn("待恢复", unknown.error)
        schedule_recovery.assert_called_once()
        self.assertTrue(schedule_recovery.call_args.kwargs["force"])
        self.assertEqual(proxy.tela_pool.active_counts()["http://tela.test"], 0)

        FakeTelaClient.video_wait_error = None
        proxy.tela_pool = tela.TelaPool({"enabled": False})
        with patch("proxy.tela.TelaClient", FakeTelaClient):
            await proxy.recover_task(task_id)

        recovered = proxy.store.get(task_id)
        self.assertEqual(recovered.status, "success")
        self.assertEqual(FakeTelaClient.wait_video_calls, ["vid-fake", "vid-fake"])
        self.assertEqual(FakeTelaClient.download_video_calls, ["vid-fake"])
        self.assertEqual(FakeTelaClient.delete_video_calls, ["vid-fake"])

    async def test_video_unknown_recovery_survives_store_reopen_without_duplicate_create(self) -> None:
        FakeTelaClient.video_wait_error = tela.TelaSubmissionUnknown("poll timeout")
        with (
            self.spec_for_scheduler(),
            patch("proxy.ComfyUIClient", FakeComfyUIClient),
            patch("proxy.tela.TelaClient", FakeTelaClient),
            patch.object(proxy, "_schedule_recovery") as schedule_recovery,
        ):
            self.enable_tela(video_model="video-model")
            result, background = await self.schedule(
                self.video_payload(), kind="video", provider="minimax_v3"
            )
            await background()

        task_id = result["task_id"]
        self.assertEqual(proxy.store.get(task_id).status, "unknown")
        schedule_recovery.assert_called_once()
        db_path = proxy.store.state_db
        output_dir = proxy.store.output_dir
        proxy.store.close()
        proxy.store = type(proxy.store)(output_dir, db_path)
        reopened = proxy.store.get(task_id)
        self.assertEqual(reopened.status, "unknown")
        self.assertEqual(reopened.provider_task_id, "vid-fake")
        self.assertEqual(proxy.store.task_executor(task_id), "tela")

        FakeTelaClient.video_wait_error = None
        proxy.tela_pool = tela.TelaPool({"enabled": False})
        with patch("proxy.tela.TelaClient", FakeTelaClient):
            await proxy.recover_task(task_id)

        recovered = proxy.store.get(task_id)
        self.assertEqual(recovered.status, "success")
        self.assertEqual(recovered.provider_task_id, "vid-fake")
        self.assertEqual(len(FakeTelaClient.create_video_calls), 1)
        self.assertEqual(FakeTelaClient.wait_video_calls, ["vid-fake", "vid-fake"])
        self.assertEqual(FakeTelaClient.download_video_calls, ["vid-fake"])
        self.assertEqual(FakeTelaClient.delete_video_calls, ["vid-fake"])

    async def test_video_create_unknown_without_id_fails_without_duplicate_recovery(self) -> None:
        FakeTelaClient.video_create_error = tela.TelaSubmissionUnknown("connection lost")
        with (
            self.spec_for_scheduler(),
            patch("proxy.ComfyUIClient", FakeComfyUIClient),
            patch("proxy.tela.TelaClient", FakeTelaClient),
            patch.object(proxy, "_schedule_recovery") as schedule_recovery,
        ):
            self.enable_tela(video_model="video-model")
            result, background = await self.schedule(
                self.video_payload(), kind="video", provider="minimax_v3"
            )
            await background()

        task = proxy.store.get(result["task_id"])
        self.assertEqual(task.status, "failed")
        self.assertIsNone(task.provider_task_id)
        self.assertEqual(proxy.store.task_executor(task.id), "tela")
        self.assertEqual(FakeTelaClient.wait_video_calls, [])
        self.assertEqual(FakeComfyUIClient.submit_calls, [])
        schedule_recovery.assert_not_called()

    async def test_video_job_expired_fails_without_duplicate_recovery(self) -> None:
        FakeTelaClient.video_wait_error = tela.TelaError(
            "tela 视频任务 vid-fake 不存在或已过期"
        )
        with (
            self.spec_for_scheduler(),
            patch("proxy.ComfyUIClient", FakeComfyUIClient),
            patch("proxy.tela.TelaClient", FakeTelaClient),
            patch.object(proxy, "_schedule_recovery") as schedule_recovery,
        ):
            self.enable_tela(video_model="video-model")
            result, background = await self.schedule(
                self.video_payload(), kind="video", provider="minimax_v3"
            )
            await background()

        task = proxy.store.get(result["task_id"])
        self.assertEqual(task.status, "failed")
        self.assertIn("不存在或已过期", task.error)
        self.assertEqual(task.provider_task_id, "vid-fake")
        self.assertEqual(proxy.store.task_executor(task.id), "tela")
        self.assertEqual(FakeTelaClient.wait_video_calls, ["vid-fake"])
        self.assertEqual(FakeTelaClient.download_video_calls, [])
        self.assertEqual(FakeTelaClient.delete_video_calls, [])
        self.assertEqual(FakeComfyUIClient.submit_calls, [])
        schedule_recovery.assert_not_called()

    async def test_video_cancellation_before_create_returns_fails_without_recovery(self) -> None:
        FakeTelaClient.video_create_started = asyncio.Event()
        FakeTelaClient.block_video_create = asyncio.Event()
        payload = self.video_payload()
        with self.spec_for_scheduler():
            spec = proxy.manager.spec_for("video", "minimax_v3", payload)
        with patch("proxy.tela.TelaClient", FakeTelaClient):
            self.enable_tela(video_model="video-model")
            task, _ = proxy.store.get_or_create(
                "video", "minimax_v3", "tela-video-create-cancel", max_active=10
            )
            worker = asyncio.create_task(
                proxy.process_task(
                    task.id,
                    "video",
                    "minimax_v3",
                    payload,
                    spec,
                    route_key="video.t2v",
                )
            )
            await asyncio.wait_for(
                FakeTelaClient.video_create_started.wait(), timeout=1
            )
            with patch.object(proxy, "_schedule_recovery") as schedule_recovery:
                worker.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await worker

        cancelled = proxy.store.get(task.id)
        self.assertEqual(cancelled.status, "failed")
        self.assertIn("取得远端任务 ID 前已取消", cancelled.error)
        self.assertIsNone(cancelled.provider_task_id)
        self.assertEqual(proxy.store.task_executor(task.id), "tela")
        schedule_recovery.assert_not_called()
        self.assertEqual(FakeTelaClient.wait_video_calls, [])
        self.assertEqual(FakeTelaClient.download_video_calls, [])
        self.assertEqual(FakeTelaClient.delete_video_calls, [])
        self.assertEqual(FakeComfyUIClient.submit_calls, [])
        self.assertEqual(proxy.tela_pool.active_counts()["http://tela.test"], 0)

    async def test_video_cancellation_after_create_preserves_recovery(self) -> None:
        FakeTelaClient.video_wait_started = asyncio.Event()
        FakeTelaClient.block_video_wait = asyncio.Event()
        payload = self.video_payload()
        with self.spec_for_scheduler():
            spec = proxy.manager.spec_for("video", "minimax_v3", payload)
        with patch("proxy.tela.TelaClient", FakeTelaClient):
            self.enable_tela(video_model="video-model")
            task, _ = proxy.store.get_or_create(
                "video", "minimax_v3", "tela-video-cancel", max_active=10
            )
            worker = asyncio.create_task(
                proxy.process_task(
                    task.id,
                    "video",
                    "minimax_v3",
                    payload,
                    spec,
                    route_key="video.t2v",
                )
            )
            await asyncio.wait_for(
                FakeTelaClient.video_wait_started.wait(), timeout=1
            )
            with patch.object(proxy, "_schedule_recovery") as schedule_recovery:
                worker.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await worker

        cancelled = proxy.store.get(task.id)
        self.assertEqual(cancelled.status, "unknown")
        self.assertEqual(cancelled.provider_task_id, "vid-fake")
        self.assertEqual(proxy.store.task_executor(task.id), "tela")
        schedule_recovery.assert_called_once()
        self.assertTrue(schedule_recovery.call_args.kwargs["force"])
        self.assertEqual(proxy.tela_pool.active_counts()["http://tela.test"], 0)

        FakeTelaClient.block_video_wait = None
        proxy.tela_pool = tela.TelaPool({"enabled": False})
        with patch("proxy.tela.TelaClient", FakeTelaClient):
            await proxy.recover_task(task.id)

        recovered = proxy.store.get(task.id)
        self.assertEqual(recovered.status, "success")
        self.assertEqual(recovered.provider_task_id, "vid-fake")
        self.assertEqual(len(FakeTelaClient.create_video_calls), 1)
        self.assertEqual(FakeTelaClient.wait_video_calls, ["vid-fake", "vid-fake"])
        self.assertEqual(FakeTelaClient.download_video_calls, ["vid-fake"])
        self.assertEqual(FakeTelaClient.delete_video_calls, ["vid-fake"])

    async def test_recovery_uses_executor_history_even_after_tela_disabled(self) -> None:
        for status in ("submitting", "running", "unknown"):
            with self.subTest(status=status):
                proxy.tela_pool = tela.TelaPool({"enabled": False})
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

    def test_service_is_persisted_with_executor_and_reopen(self) -> None:
        task, _ = proxy.store.get_or_create(
            "image", "minimax", "tela-service-record", max_active=10
        )
        proxy.store.mark_tela_submitting(
            task.id, "http://tela.test", service="image.edit"
        )
        record = proxy.store.get(task.id)
        self.assertEqual(record.executor, "tela")
        self.assertEqual(record.service, "image.edit")
        db_path = proxy.store.state_db
        output_dir = proxy.store.output_dir
        proxy.store.close()

        reopened = type(proxy.store)(output_dir, db_path)
        try:
            reopened_record = reopened.get(task.id)
            self.assertEqual(reopened_record.executor, "tela")
            self.assertEqual(reopened_record.service, "image.edit")
        finally:
            reopened.close()
        proxy.store = type(proxy.store)(output_dir, db_path)

    def test_legacy_executor_table_gains_service_column(self) -> None:
        old_task, _ = proxy.store.get_or_create(
            "video", "minimax_v3", "legacy-executor-service", max_active=10
        )
        with proxy.store._lock:
            proxy.store._conn.execute("DROP TABLE task_executors")
            proxy.store._conn.execute(
                "CREATE TABLE task_executors ("
                "task_id TEXT PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE, "
                "executor TEXT NOT NULL)"
            )
            proxy.store._conn.execute(
                "INSERT INTO task_executors(task_id, executor) VALUES(?, 'tela')",
                (old_task.id,),
            )
            proxy.store._conn.commit()
        db_path = proxy.store.state_db
        output_dir = proxy.store.output_dir
        proxy.store.close()

        reopened = type(proxy.store)(output_dir, db_path)
        try:
            migrated = reopened.get(old_task.id)
            self.assertEqual(migrated.executor, "tela")
            self.assertIsNone(migrated.service)
            new_task, _ = reopened.get_or_create(
                "video", "minimax_v3", "legacy-new-task", max_active=10
            )
            reopened.mark_submitting(
                new_task.id, executor="comfyui", service="h3 t2v"
            )
            record = reopened.get(new_task.id)
            self.assertEqual(record.executor, "comfyui")
            self.assertEqual(record.service, "h3 t2v")
        finally:
            reopened.close()
        proxy.store = type(proxy.store)(output_dir, db_path)


if __name__ == "__main__":
    unittest.main()
