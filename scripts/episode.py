"""Build the same pet story for Renoise MCP or three standalone video APIs."""
import argparse
import base64
import json
import sys
from pathlib import Path

from story import ROOT, SLOTS, cast_info, cuts, image_prompts, read, render
from transport import generate, upload_sand

PROVIDERS = ("mcp", "magi", "openrouter", "minimax")
MIME = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}


def validate_files(paths):
    if len(set(paths)) != 3:
        raise ValueError("左角色、右角色和空景需要三张不同的图")
    for p in paths:
        if not p.is_file() or p.suffix.lower() not in MIME or not 0 < p.stat().st_size < 30_000_000:
            raise ValueError(f"找不到有效的 PNG、JPG 或 WebP，或文件超过大小限制。请检查 {p.name}")
        with p.open("rb") as f:
            head = f.read(12)
        kind = MIME[p.suffix.lower()]
        if not {"image/png": head.startswith(b"\x89PNG\r\n\x1a\n"),
                "image/jpeg": head.startswith(b"\xff\xd8\xff"),
                "image/webp": head.startswith(b"RIFF") and head[8:12] == b"WEBP"}[kind]:
            raise ValueError(f"图像格式与文件名不符。请检查 {p.name}")


def data_url(p):
    data = base64.b64encode(p.read_bytes()).decode("ascii")
    return "data:" + MIME[p.suffix.lower()] + ";base64," + data


def build(provider, refs, prompt, seconds, ratio, resolution=None):
    if provider == "mcp":
        task = dict(kind="video", model="magi-2-cn", skillId="director", prompt=prompt,
                    ratio=ratio, duration=seconds,
                    references=[dict(materialId=i, role="reference_image") for i in refs])
        if resolution:
            task["resolution"] = resolution
        return {"tasks": [task]}
    if provider == "magi":
        parts = [{"type": "text", "text": prompt}]
        parts.extend({"type": "reference_image", "image": {"assetId": str(i)}} for i in refs)
        return dict(model="magi-2", duration=seconds, aspectRatio=ratio, resolution="1080p",
                    generateAudio=True, enhancePrompt=False, parts=parts)
    images = [{"type": "image_url", "image_url": {"url": item}} for item in refs]
    if provider == "openrouter":
        return dict(model="bytedance/seedance-2.5", prompt=prompt, duration=seconds,
                    aspect_ratio=ratio, resolution=resolution or "1080p",
                    generate_audio=True, input_references=images)
    if provider == "minimax":
        if seconds > 15:
            raise ValueError("H3 单次最多 15 秒")
        content = [{"type": "text", "text": prompt}]
        content.extend(dict(im, role="reference_image") for im in images)
        return dict(model="MiniMax-H3", duration=seconds, ratio=ratio, content=content,
                    resolution=resolution or "768P", generate_audio=True, response_format="task")
    raise ValueError("未知接口")


def arguments():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="mode", required=True)
    for mode in ("art", "preview", "run", "resume"):
        cmd = commands.add_parser(mode)
        if mode != "art":
            cmd.add_argument("provider", choices=PROVIDERS if mode == "preview" else PROVIDERS[1:])
        if mode != "resume":
            cmd.add_argument("--cast", type=Path, default=ROOT / "examples/cats.json")
        if mode in ("preview", "run"):
            cmd.add_argument("--story", type=Path, default=ROOT / "examples/sleepy.json")
            cmd.add_argument("--part", type=int, choices=(1, 2))
            cmd.add_argument("--resolution")
        if mode == "preview":
            cmd.add_argument("--ids", nargs=3, type=int, help="Renoise IDs in left/right/scene order")
        if mode in ("run", "resume"):
            cmd.add_argument("--output", type=Path, required=True)
            cmd.add_argument("--region", choices=("cn", "global"), default="global")
            cmd.add_argument("--timeout", default=1800, type=int)
        if mode == "run":
            cmd.add_argument("--confirm-paid", required=True, action="store_true",
                             help="Upload the specified images and create ONE billable task")
        if mode == "resume":
            cmd.add_argument("--task-id", required=True)
    return cli.parse_args()


def make(args):
    provider = args.provider
    dry = args.mode == "preview"
    cast = cast_info(args.cast)
    story = read(args.story)
    ratio = cast["scene"]["ratio"]
    slices = cuts(story, provider)
    if args.part is not None:
        if len(slices) != 2:
            raise ValueError("--part 只适用于需要分两段的 MiniMax 剧本")
        slices = [slices[args.part-1]]
    if not dry and len(slices) != 1:
        raise ValueError("请选择 --part 1 或 --part 2。一次 run 只提交一段")
    allowed = {"magi": ("1080p",), "openrouter": ("480p", "720p", "1080p"),
               "minimax": ("768P", "2K"), "mcp": ("480p", "720p", "1080p")}
    if args.resolution is not None and args.resolution not in allowed[provider]:
        raise ValueError(f"本配置支持的分辨率为 {allowed[provider]}")
    files = [(args.cast.parent / cast[k]["image"]).resolve() for k in SLOTS]
    ids = getattr(args, "ids", None)
    if ids is not None and (provider != "mcp" or len(set(ids)) != 3 or min(ids) <= 0):
        raise ValueError("--ids 仅用于 MCP，依次填入三个不同的正整数素材 ID")
    if provider == "mcp":
        refs = ids or ["<LEFT_ID>", "<RIGHT_ID>", "<SCENE_ID>"]
        labels = [f"@material:{i}" for i in refs]
    elif provider == "magi":
        labels = ["@Image1", "@Image2", "@Image3"]
        refs = ["<LEFT_ASSET>", "<RIGHT_ASSET>", "<SCENE_ASSET>"]
    else:
        labels = ["图1", "图2", "图3"]
        refs = [f"<{s} local image as data URL>" for s in SLOTS]
    prompts = [render(cast, story, start, stop, labels) for start, stop in slices]
    limit = {"magi": 15000, "minimax": 7000}.get(provider, 5000)
    if any(len(p) > limit for p in prompts):
        raise ValueError(f"请先把每条提示词精简至 {limit} 字符内")
    if dry:
        if not ids:
            for key, path in zip(SLOTS, files):
                status = "已找到" if path.is_file() else "待准备"
                print(f"{key}  {path.name}  {status}", file=sys.stderr)
    else:
        if args.output.suffix.lower() != ".mp4" or args.output.exists() or args.output.is_symlink():
            raise ValueError("请选择尚不存在的 .mp4 输出文件")
        if args.output.with_suffix(args.output.suffix + ".task.json").exists():
            raise ValueError("已有同名任务记录，请先核对任务 ID 并使用 resume")
        validate_files(files)
        if provider == "magi":
            refs = [upload_sand(path, args.region) for path in files]
        else:
            refs = [data_url(path) for path in files]
    results = [build(provider, refs, p, end-start, ratio, args.resolution)
               for p, (start, end) in zip(prompts, slices)]
    if provider == "minimax" and any(len(json.dumps(b, ensure_ascii=False).encode()) > 64_000_000
                                     for b in results):
        raise ValueError("MiniMax 请求体超过 64 MB，请先压缩图片")
    return results


def main():
    args = arguments()
    if args.mode == "art":
        print("\n\n".join(image_prompts(cast_info(args.cast))))
        return
    if args.mode in ("run", "resume"):
        if args.timeout <= 0 or (args.provider == "openrouter" and args.region != "global"):
            raise ValueError("等待时限需为正数，OpenRouter 需使用 global")
    if args.mode == "resume":
        generate(args.provider, None, args.output, args.region, args.task_id, args.timeout)
        return
    payloads = make(args)
    if args.mode == "preview":
        print(json.dumps(payloads[0] if len(payloads) == 1 else payloads, ensure_ascii=False, indent=2))
    else:
        generate(args.provider, payloads[0], args.output, args.region, timeout=args.timeout)


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    try:
        main()
    except (KeyError, TypeError, IndexError, ValueError, RuntimeError, OSError) as err:
        sys.exit(f"请检查配置或文件。{err}")
