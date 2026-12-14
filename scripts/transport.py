"""Single-submit async video transport. Only task IDs, never URLs or keys, are logged."""

import json
import os
import re
import secrets
import shutil
import sys
import tempfile
import time
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


_ENDPOINTS = {
    ("magi", "global"): "https://api.sand.ai",
    ("magi", "cn"): "https://api.sandai.cn",
    ("minimax", "global"): "https://api.minimax.io",
    ("minimax", "cn"): "https://api.minimax.cn",
    ("openrouter", "global"): "https://openrouter.ai",
}
# API key, POST path, GET prefix, pending states, success state.
_JOBS = {
    "magi": ("SAND_API_KEY", "/v2/generations", "/v2/generations/", {"queued", "processing"}, "succeeded"),
    "minimax": ("MINIMAX_API_KEY", "/v2/video_generation", "/v2/query/video_generation/", {"queued", "running"}, "succeeded"),
    "openrouter": ("OPENROUTER_API_KEY", "/api/v1/videos", "/api/v1/videos/", {"pending", "in_progress"}, "completed"),
}


def _settings(provider, region):
    origin = _ENDPOINTS.get((provider, region))
    if not origin:
        raise RuntimeError("请检查服务商和地区，OpenRouter 仅支持 global。")
    if provider == "openrouter":
        origin = os.environ.get("OPENROUTER_API_ORIGIN") or origin
        if origin not in {"https://openrouter.ai", "https://eu.openrouter.ai", "https://us.openrouter.ai"}:
            raise RuntimeError("OPENROUTER_API_ORIGIN 必须是 OpenRouter 官方全球、美国或欧洲站点。")
    name = _JOBS[provider][0]
    key = os.environ.get(name, "").strip()
    if not re.fullmatch(r"[!-~]+", key):
        raise RuntimeError(f"请先配置有效的环境变量 {name}。")
    return origin, "Bearer " + key


def _remaining(deadline):
    left = deadline - time.monotonic()
    if left <= 0:
        raise RuntimeError("本地等待超时。请用任务 ID 续查，勿重复提交。")
    return min(left, 90)


def _https(url):
    if isinstance(url, str) and url.isascii() and not re.search(r"[\x00-\x20\\\x7f]", url):
        try:
            parts = urlsplit(url)
            if (parts.scheme == "https" and parts.hostname and parts.username is None
                    and not parts.fragment and parts.port in (None, 443)):
                return url
        except ValueError:
            pass
    raise RuntimeError("没有有效的 HTTPS 下载地址，请检查任务状态或重新查询。")


def _openrouter_link(origin, value, job, *, content=False):
    """Preserve all query parameters, but authenticate only the selected origin and job."""
    if isinstance(value, str) and value.startswith("/api/v1/videos/"):
        value = origin + value
    parts = urlsplit(_https(value))
    host = urlsplit(origin).netloc
    expected = f"/api/v1/videos/{job}" + ("/content" if content else "")
    if parts.netloc not in {host, host + ":443"} or parts.path != expected or "#" in value:
        raise RuntimeError("OpenRouter 返回的链接与所选站点或任务不匹配，已停止。")
    return value


class _ApiRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise RuntimeError("API 请求被重定向，已停止。")


class _DownloadRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if req.has_header("Authorization"):
            raise RuntimeError("带鉴权的下载请求被重定向，已停止。")
        return super().redirect_request(req, fp, code, msg, headers, _https(newurl))


_API = build_opener(_ApiRedirect())
_MEDIA = build_opener(_DownloadRedirect())


def _json(url, auth, deadline, data=None, mime="application/json"):
    req = Request(url, data=data, headers={"Accept": "application/json"})
    req.add_unredirected_header("Authorization", auth)
    if data is not None:
        req.add_header("Content-Type", mime)
    try:
        with _API.open(req, timeout=_remaining(deadline)) as response:
            result = json.loads(response.read(2_097_152))
    except HTTPError as exc:
        # A failed Sand request can still identify an accepted generation.
        if url.endswith("/v2/generations") and data is not None:
            try:
                job = json.loads(exc.read(65536))["details"]["generation_id"]
                if re.fullmatch(r"[1-9][0-9]{0,18}", str(job)):
                    return {"id": str(job)}
            except (ValueError, TypeError, KeyError, OSError, HTTPException):
                pass
        raise RuntimeError(f"生成服务返回 HTTP {exc.code}，请在平台查看详情。") from None
    except (OSError, HTTPException, ValueError):
        raise RuntimeError("无法访问生成服务或解析响应，请核对网络与平台记录。") from None
    if not isinstance(result, dict):
        raise RuntimeError("生成服务返回了未知格式。")
    return result


def upload_sand(path: Path, region: str = "global") -> str:
    """Upload one reference image to the same Sand organization used for generation."""
    origin, auth = _settings("magi", region)
    ext = path.suffix.lower()
    if ext not in {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff", ".gif", ".heic", ".heif"}:
        raise RuntimeError("Sand AI 不支持此参考图扩展名。")
    try:
        with path.open("rb") as file:
            data = file.read(30_000_000)
    except OSError:
        raise RuntimeError("无法打开要上传的参考图。") from None
    if not 0 < len(data) < 30_000_000:
        raise RuntimeError("每张参考图需非空且小于 30 MB。")
    boundary = secrets.token_hex(24)
    header = (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; '
              f'filename="reference{ext}"\r\nContent-Type: application/octet-stream\r\n\r\n')
    payload = header.encode() + data + f"\r\n--{boundary}--\r\n".encode()
    result = _json(origin + "/v1/assets", auth, time.monotonic() + 90, payload,
                   f"multipart/form-data; boundary={boundary}")
    asset = str(result.get("id", ""))
    if not re.fullmatch(r"[1-9][0-9]{0,18}", asset) or int(asset) >= 2**63:
        raise RuntimeError("Sand AI 未返回有效素材 ID。")
    return asset


def _download(url, output, deadline, auth=None):
    req = Request(_https(url))
    if auth:
        req.add_unredirected_header("Authorization", auth)
    try:
        with tempfile.TemporaryFile(dir=output.parent) as tmp:
            with _MEDIA.open(req, timeout=_remaining(deadline)) as src:
                while True:
                    _remaining(deadline)
                    chunk = src.read(256 * 1024)
                    if not chunk:
                        break
                    tmp.write(chunk)
                expected = src.headers.get("Content-Length")
                if expected and int(expected) != tmp.tell():
                    raise RuntimeError("视频下载不完整，请用任务 ID 续查。")
            tmp.seek(0)
            if tmp.read(12)[4:8] != b"ftyp":
                raise RuntimeError("下载结果不是 MP4，请核对平台任务。")
            tmp.seek(0)
            with output.open("xb") as dest:
                try:
                    shutil.copyfileobj(tmp, dest)
                    dest.flush()
                except OSError:
                    dest.close()
                    output.unlink()
                    raise
    except (OSError, HTTPException, ValueError):
        raise RuntimeError("下载或保存失败。请用任务 ID 续查，勿重复提交。") from None


def _check_id(value):
    if (type(value) not in (int, str)
            or not re.fullmatch(r"[a-zA-Z0-9_-][a-zA-Z0-9._-]{0,255}", str(value))):
        raise RuntimeError("缺少有效任务 ID，请先核对平台记录。")
    return str(value)


def _submit(provider, region, body, output, origin, auth, deadline):
    if not isinstance(body, dict) or not body:
        raise RuntimeError("新任务需提供非空 JSON 请求体。")
    try:
        data = json.dumps(body, ensure_ascii=False, allow_nan=False).encode()
    except (ValueError, TypeError):
        raise RuntimeError("请求体无法序列化为 JSON。") from None
    record = output.with_suffix(output.suffix + ".task.json")
    try:
        with record.open("x", encoding="utf-8") as handle:
            state = {"provider": provider, "region": region, "task_id": None}
            json.dump(state, handle)
            handle.flush()
            try:
                reply = _json(origin + _JOBS[provider][1], auth, deadline, data)
                job = _check_id(reply.get("task_id" if provider == "minimax" else "id"))
            except RuntimeError as error:
                raise RuntimeError(f"{error} 提交结果未确认，请先查平台任务记录，勿重发。") from None
            print(f"任务 ID {job}", file=sys.stderr, flush=True)
            state["task_id"] = job
            handle.seek(0)
            json.dump(state, handle)
            handle.truncate()
    except FileExistsError:
        raise RuntimeError(f"任务记录已存在，请查阅 {record.name} 后用已有 ID 续查。") from None
    except OSError:
        raise RuntimeError("任务记录写入失败，请核对平台任务，勿重复提交。") from None
    return job, reply.get("polling_url")


def generate(provider: str, body: dict | None, output: Path, region: str = "global",
             task_id: str | None = None, timeout: int = 1800) -> None:
    """Submit once or resume by ID, then poll and download the MP4 without overwriting."""
    origin, auth = _settings(provider, region)
    if type(timeout) is not int or timeout <= 0:
        raise RuntimeError("等待时限应为正整数秒。")
    if output.suffix.lower() != ".mp4" or output.exists() or output.is_symlink():
        raise RuntimeError("请选择尚不存在的 .mp4 输出路径。")
    try:
        output.parent.mkdir(parents=True, exist_ok=True)
    except OSError:
        raise RuntimeError("无法创建输出目录。") from None
    deadline = time.monotonic() + timeout
    _, _, prefix, pending, success = _JOBS[provider]
    if task_id is None:
        job, link = _submit(provider, region, body, output, origin, auth, deadline)
        poll_url = (_openrouter_link(origin, link, job) if provider == "openrouter"
                    else origin + prefix + job)
    else:
        job = _check_id(task_id)
        print(f"续查任务 ID {job}", file=sys.stderr, flush=True)
        poll_url = origin + prefix + job

    while True:
        reply = _json(poll_url, auth, deadline)
        item = reply.get("task", reply) if provider == "minimax" else reply
        if not isinstance(item, dict) or str(item.get("id", job)) != job:
            raise RuntimeError("任务信息与当前任务不匹配。")
        status = item.get("status")
        if status == success:
            break
        if status in ("failed", "canceled", "cancelled", "expired"):
            raise RuntimeError(f"任务 {job} 已终止（{status}），请在平台查看详情。")
        if not isinstance(status, str) or status not in pending:
            raise RuntimeError("未知任务状态，请用任务 ID 到平台核对。")
        time.sleep(min(30 if provider == "openrouter" else 10, _remaining(deadline)))

    if provider == "openrouter":
        links = item.get("unsigned_urls")
        if not isinstance(links, list) or not links:
            raise RuntimeError("OpenRouter 尚未返回下载链接，请用任务 ID 续查。")
        _download(_openrouter_link(origin, links[0], job, content=True), output, deadline, auth)
    else:
        field, key = ("content", "url") if provider == "minimax" else ("output", "videoUrl")
        content = item.get(field)
        _download(content.get(key) if isinstance(content, dict) else None, output, deadline)
    print(f"已保存 {output}", file=sys.stderr, flush=True)
