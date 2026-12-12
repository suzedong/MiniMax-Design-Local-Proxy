from __future__ import annotations

import argparse
import asyncio
import base64
import json
import mimetypes
import secrets
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import design_vibe  # noqa: E402
from comfy import ComfyUIClient, ComfyUIError  # noqa: E402
from workflows import WorkflowError, WorkflowManager  # noqa: E402

BACKGROUNDS = design_vibe.RELIGHT_BACKGROUNDS


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def write_json(path: Path, value: Any) -> None:
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def load_request(path: Path | None) -> tuple[dict[str, Any], dict[str, Any]]:
    if path is None:
        return {}, {}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("--request JSON 顶层必须是对象")
    inputs = data.get("inputs", data)
    if not isinstance(inputs, dict):
        raise ValueError("--request 的 inputs 必须是对象")
    params = data.get("params", {})
    if params is None:
        params = {}
    if not isinstance(params, dict):
        raise ValueError("--request 的 params 必须是对象")
    return inputs, params


def parse_lights(values: Sequence[Any]) -> list[tuple[int, dict[str, Any]]]:
    return design_vibe.parse_relight_lights(values)


def resolve_probe(args: argparse.Namespace) -> dict[str, Any]:
    inputs, params = load_request(args.request)

    def choose(cli_value: Any, key: str, default: Any = None) -> Any:
        if cli_value is not None:
            return cli_value
        value = inputs.get(key)
        return default if value is None else value

    source = choose(args.source, "input_img")
    if not isinstance(source, str) or not source.strip():
        raise ValueError("必须通过 --source 或 --request.inputs.input_img 提供源图")
    reference = choose(args.reference, "reference_img")
    if reference is not None and not isinstance(reference, str):
        raise ValueError("reference_img 必须是图片 URL 或本地路径")
    if isinstance(reference, str) and not reference.strip():
        reference = None

    raw_lights = (
        args.light
        if args.light is not None
        else [inputs.get(f"light{index}", "") for index in range(1, 4)]
    )
    background = str(choose(args.background, "background", "default")).strip()
    if background not in BACKGROUNDS:
        raise ValueError("background 必须是 default、black 或 white")
    effect = str(choose(args.effect, "effect", "default")).strip() or "default"
    intent = (
        args.intent
        if args.intent is not None
        else inputs.get("user_intent")
        or params.get("user_intent")
        or inputs.get("prompt")
        or params.get("prompt")
        or "Relight"
    )
    if not isinstance(intent, str):
        raise ValueError("user_intent 必须是字符串")
    intent = intent.strip() or "Relight"
    seed = args.seed if args.seed is not None else secrets.randbelow(2**31)
    return {
        "source": source.strip(),
        "reference": reference.strip() if isinstance(reference, str) else None,
        "lights": parse_lights(raw_lights),
        "background": background,
        "effect": effect,
        "intent": intent,
        "seed": seed,
        "resolution": args.resolution,
    }


def build_prompt(probe: dict[str, Any]) -> str:
    return design_vibe.relight_prompt(
        probe["lights"],
        has_reference=bool(probe["reference"]),
        background=probe["background"],
        effect=probe["effect"],
        intent=probe["intent"],
    )


def asset_source(value: str) -> str:
    if value.startswith(("http://", "https://", "data:", "//")):
        return value
    path = Path(value).expanduser()
    if not path.is_file():
        raise ValueError(
            f"素材既不是 HTTP(S)/data URL，也不是存在的本地文件：{value}"
        )
    media_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{media_type};base64,{encoded}"


def build_payload(probe: dict[str, Any]) -> dict[str, Any]:
    references = [asset_source(probe["source"])]
    if probe["reference"]:
        references.append(asset_source(probe["reference"]))
    payload: dict[str, Any] = {
        "prompt": build_prompt(probe),
        "reference_images": references,
        "seed": probe["seed"],
    }
    if probe["resolution"]:
        payload["resolution"] = probe["resolution"]
    return payload


def describe_asset(value: str | None) -> str | None:
    if value is None:
        return None
    if value.startswith("data:"):
        return f"<data URL: {len(value)} characters>"
    return value


def request_metadata(probe: dict[str, Any], prompt: str) -> dict[str, Any]:
    return {
        "created_at": now_iso(),
        "source": describe_asset(probe["source"]),
        "reference": describe_asset(probe["reference"]),
        "lights": [
            {"slot": index, **light} for index, light in probe["lights"]
        ],
        "background": probe["background"],
        "effect": probe["effect"],
        "intent": probe["intent"],
        "seed": probe["seed"],
        "resolution": probe["resolution"],
        "prompt": prompt,
        "approximation": (
            "H3 Image Edit prompt/reference-image probe; light values are not "
            "translated into dedicated relight controls or geometric guarantees."
        ),
    }


def finalize_outputs(files: list[Any], output_dir: Path) -> list[Any]:
    for index, file in enumerate(files):
        filename = Path(file.filename).name
        target = output_dir / filename
        if target.exists():
            target = output_dir / f"{Path(filename).stem}-{index + 1}{Path(filename).suffix}"
        file.path.replace(target)
        file.path = target
    return files


def comfy_settings(manager: WorkflowManager, base_url: str | None) -> dict[str, Any]:
    settings = dict(manager.config.get("comfyui", {}))
    if base_url:
        settings["base_url"] = base_url
    else:
        urls = settings.get("base_urls")
        if isinstance(urls, list) and urls:
            settings["base_url"] = urls[0]
    if "image_max_wait_seconds" in settings:
        settings["max_wait_seconds"] = settings["image_max_wait_seconds"]
    return settings


async def run_probe(args: argparse.Namespace, probe: dict[str, Any]) -> None:
    manager = WorkflowManager(args.config)
    payload = build_payload(probe)
    prompt = payload["prompt"]
    spec = manager.spec_for("image", "minimax", payload)

    if args.dry_run:
        async def placeholder_upload(_: Any) -> str:
            return "dry-run-reference.png"

        workflow = await manager.render(spec, payload, placeholder_upload)
        print(prompt)
        print(
            "\nDRY-RUN OK: "
            f"nodes={len(workflow)}, references={len(payload['reference_images'])}, "
            f"seed={probe['seed']}, template={spec['template']}"
        )
        return

    output_root = args.output_dir.resolve()
    run_dir = output_root / (
        f"{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}"
        f"-seed{probe['seed']}-{uuid.uuid4().hex[:8]}"
    )
    run_dir.mkdir(parents=True, exist_ok=False)
    write_json(run_dir / "request.json", request_metadata(probe, prompt))

    settings = comfy_settings(manager, args.base_url)
    result: dict[str, Any] = {
        "status": "rendered",
        "created_at": now_iso(),
        "seed": probe["seed"],
        "base_url": settings.get("base_url"),
    }
    async with ComfyUIClient(settings) as client:
        workflow = await manager.render(spec, payload, client.upload_image)
        write_json(run_dir / "workflow.json", workflow)
        result["status"] = "submitting"
        write_json(run_dir / "result.json", result)
        deadline = time.monotonic() + client.max_wait
        print(f"COMFY {client.base_url}", flush=True)
        print(f"RUN_DIR {run_dir}", flush=True)
        try:
            prompt_id = await client.submit(
                workflow,
                client_id=f"h3-relight-probe-{uuid.uuid4().hex}",
                deadline=deadline,
            )
            result.update(status="running", prompt_id=prompt_id)
            write_json(run_dir / "result.json", result)
            print(f"SUBMITTED {prompt_id}", flush=True)

            def observe(phase: str, outcome: str, elapsed: float) -> None:
                print(f"{phase} {outcome} ({elapsed:.1f}s)", flush=True)

            files = await client.wait_for_result(
                prompt_id,
                "image",
                run_dir,
                deadline=deadline,
                phase_observer=observe,
            )
            finalize_outputs(files, run_dir)
            result.update(
                status="succeeded",
                finished_at=now_iso(),
                outputs=[
                    {
                        "filename": file.filename,
                        "path": str(file.path),
                        "media_type": file.media_type,
                    }
                    for file in files
                ],
            )
            write_json(run_dir / "result.json", result)
            for file in files:
                print(f"OUTPUT {file.path}", flush=True)
        except Exception as exc:
            result.update(
                status="failed",
                finished_at=now_iso(),
                error=f"{type(exc).__name__}: {exc}",
            )
            write_json(run_dir / "result.json", result)
            raise
    print(f"RESULT {run_dir / 'result.json'}", flush=True)


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "H3 Image Edit 重打光近似探针。可读取 Design relight /run 请求 JSON，"
            "或将 light JSON 字符串转成粗粒度提示词；不是 Design 重打光的生产适配。"
        )
    )
    parser.add_argument(
        "--request",
        type=Path,
        help="Design /vibe/dag/.../run 请求 JSON（顶层含 inputs，或直接为 inputs）",
    )
    parser.add_argument("--source", help="源图本地路径、HTTP(S) URL 或 data URL")
    parser.add_argument("--reference", help="可选的第二张 3D 灯光参考图")
    parser.add_argument(
        "--light",
        action="append",
        help=(
            "路灯参数 JSON 字符串，可重复 1–3 次；提供后覆盖 --request 的 light1–3。"
            "例：'{\"lightType\":\"spotlight\",\"lightness\":\"5.0\","
            "\"azimuth\":\"45\",\"elevation\":\"30\",\"kelvin\":\"6500K\"}'"
        ),
    )
    parser.add_argument("--background", choices=sorted(BACKGROUNDS))
    parser.add_argument("--effect", help="效果字符串；default 表示无额外效果")
    parser.add_argument("--intent", help="用户重打光意图，默认读取 user_intent/prompt")
    parser.add_argument("--seed", type=int, help="随机种子；省略时生成并记录")
    parser.add_argument("--resolution", choices=("1K", "2K", "4K"))
    parser.add_argument(
        "--config",
        type=Path,
        default=ROOT / "config.yaml",
        help="工作流与 ComfyUI 配置，默认使用仓库 config.yaml",
    )
    parser.add_argument("--base-url", help="覆盖 ComfyUI 地址；否则使用 base_urls 第一项")
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=ROOT / "generated_files" / "relight-probe",
        help="真实任务的请求、工作流、结果 JSON 和图片输出根目录",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="只校验输入并离线渲染工作流，不上传图片、不提交任务",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        probe = resolve_probe(args)
        asyncio.run(run_probe(args, probe))
    except (ValueError, OSError, WorkflowError, ComfyUIError) as exc:
        print(f"ERROR {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
