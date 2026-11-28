from __future__ import annotations

import io
import json
import os
import secrets
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image, ImageOps, UnidentifiedImageError


ROOT = Path(__file__).resolve().parent
MODEL_DIR = Path(os.environ.get("QWEN_IMAGE_MODEL_DIR", r"E:\install build\Qwen-Image-2.1"))
GENERATED_DIR = ROOT / "generated"
GENERATED_DIR.mkdir(exist_ok=True)
MAX_REFERENCE_IMAGES = 10
MAX_FILE_BYTES = 20 * 1024 * 1024
MAX_IMAGE_PIXELS = 36_000_000
RATIOS = {
    "1:1": (2048, 2048),
    "4:3": (2400, 1792),
    "3:4": (1792, 2400),
    "3:2": (2528, 1696),
    "2:3": (1696, 2528),
    "16:9": (2752, 1536),
    "9:16": (1536, 2752),
}

app = FastAPI(title="Qwen Image Studio")
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
app.mount("/generated", StaticFiles(directory=GENERATED_DIR), name="generated")

_lock = threading.Lock()
_jobs: dict[str, dict] = {}
_pipeline = None


def dimensions(ratio: str, resolution: str) -> tuple[int, int]:
    if ratio not in RATIOS or resolution not in {"1K", "2K"}:
        raise ValueError("不支持的比例或分辨率")
    width, height = RATIOS[ratio]
    if resolution == "1K":
        return width // 2, height // 2
    return width, height


def build_prompt(prompt: str, transparent: bool) -> str:
    prompt = prompt.strip()
    if not prompt:
        raise ValueError("请输入提示词")
    if len(prompt) > 5000:
        raise ValueError("提示词不能超过 5000 个字符")
    if transparent:
        return "This is an RGBA image with transparency. The background is transparent. " + prompt
    return prompt


def _load_pipeline():
    global _pipeline
    if _pipeline is not None:
        return _pipeline
    if not (MODEL_DIR / "model_index.json").is_file():
        raise RuntimeError(f"找不到本地模型：{MODEL_DIR}")
    import torch
    from diffusers import QwenImage21Pipeline, PipelineQuantizationConfig
    from diffusers import BitsAndBytesConfig as DiffusersBitsAndBytesConfig
    from transformers import BitsAndBytesConfig as TransformersBitsAndBytesConfig

    if not torch.cuda.is_available():
        raise RuntimeError("未检测到 CUDA 显卡。请检查 NVIDIA 驱动和 CUDA 版 PyTorch。")
    quantization_config = PipelineQuantizationConfig(
        quant_mapping={
            "transformer": DiffusersBitsAndBytesConfig(
                load_in_4bit=True, bnb_4bit_compute_dtype=torch.bfloat16
            ),
            "text_encoder": TransformersBitsAndBytesConfig(
                load_in_4bit=True, bnb_4bit_compute_dtype=torch.bfloat16
            ),
        }
    )
    pipe = QwenImage21Pipeline.from_pretrained(
        str(MODEL_DIR), dtype=torch.bfloat16, local_files_only=True,
        quantization_config=quantization_config, device_map="cuda",
    )
    pipe.set_progress_bar_config(disable=True)
    _pipeline = pipe
    return pipe


def _run_job(job_id: str, settings: dict, references: list[Image.Image]) -> None:
    try:
        _jobs[job_id].update(status="loading", message="正在加载本地模型…")
        pipe = _load_pipeline()
        import torch

        seed = settings["seed"]
        if seed < 0:
            seed = secrets.randbelow(2**32)
        _jobs[job_id].update(status="running", message="正在生成…", seed=seed)

        def on_step_end(_pipe, step, _timestep, callback_kwargs):
            _jobs[job_id]["progress"] = round((step + 1) / settings["steps"] * 100)
            return callback_kwargs

        kwargs = dict(
            prompt=build_prompt(settings["prompt"], settings["transparent"]),
            width=settings["width"],
            height=settings["height"],
            num_inference_steps=settings["steps"],
            true_cfg_scale=settings["cfg"],
            output_resolution=settings["reference_resolution"],
            generator=torch.Generator(device="cuda").manual_seed(seed),
            callback_on_step_end=on_step_end,
        )
        if settings["cfg"] > 1:
            kwargs["negative_prompt"] = settings["negative_prompt"] or " "
        if references:
            kwargs["image"] = references if len(references) > 1 else references[0]
        with torch.inference_mode():
            result = pipe(**kwargs).images[0]

        filename = f"{datetime.now().strftime('%Y%m%d-%H%M%S')}-{job_id[:8]}.png"
        result.save(GENERATED_DIR / filename)
        metadata = {**settings, "seed": seed, "reference_count": len(references), "file": filename}
        (GENERATED_DIR / f"{Path(filename).stem}.json").write_text(
            json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        _jobs[job_id].update(
            status="done", message="生成完成", progress=100,
            image_url=f"/generated/{filename}", filename=filename,
        )
    except Exception as exc:
        message = str(exc)
        if "out of memory" in message.lower():
            message = "显存不足。请改用 1K 分辨率并减少参考图后重试。"
        _jobs[job_id].update(status="error", message=message, progress=0)
        try:
            import torch
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except Exception:
            pass
    finally:
        for image in references:
            image.close()
        _lock.release()


@app.get("/")
def index():
    return FileResponse(ROOT / "static" / "index.html")


@app.get("/api/status")
def status():
    return {
        "model_path": str(MODEL_DIR),
        "model_found": (MODEL_DIR / "model_index.json").is_file(),
        "busy": _lock.locked(),
        "max_references": MAX_REFERENCE_IMAGES,
    }


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str):
    job = _jobs.get(job_id)
    if job is None:
        raise HTTPException(404, "任务不存在")
    return job


@app.post("/api/generate")
async def generate(
    prompt: str = Form(...),
    negative_prompt: str = Form(""),
    ratio: str = Form("1:1"),
    resolution: str = Form("1K"),
    steps: int = Form(40),
    seed: int = Form(-1),
    cfg: float = Form(1.0),
    reference_resolution: int = Form(512),
    transparent: bool = Form(False),
    references: list[UploadFile] | None = File(None),
):
    try:
        build_prompt(prompt, transparent)
        width, height = dimensions(ratio, resolution)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if not 10 <= steps <= 80 or not 1 <= cfg <= 5 or not -1 <= seed < 2**32:
        raise HTTPException(422, "步数、引导强度或随机种子超出范围")
    if reference_resolution not in {512, 768, 1024}:
        raise HTTPException(422, "参考图解析度必须是 512、768 或 1024")
    if len(negative_prompt) > 5000:
        raise HTTPException(422, "负面提示词不能超过 5000 个字符")
    if not (MODEL_DIR / "model_index.json").is_file():
        raise HTTPException(503, f"找不到本地模型：{MODEL_DIR}")
    uploads = references or []
    if len(uploads) > MAX_REFERENCE_IMAGES:
        raise HTTPException(422, "最多上传 10 张参考图")
    if not _lock.acquire(blocking=False):
        raise HTTPException(409, "已有生成任务，请等待完成")

    images: list[Image.Image] = []
    try:
        for upload in uploads:
            raw = await upload.read(MAX_FILE_BYTES + 1)
            if len(raw) > MAX_FILE_BYTES:
                raise HTTPException(422, f"参考图 {upload.filename} 超过 20 MB")
            try:
                with Image.open(io.BytesIO(raw)) as source:
                    if source.width * source.height > MAX_IMAGE_PIXELS:
                        raise HTTPException(422, "参考图像素过大，请缩小后上传")
                    source.load()
                    image = ImageOps.exif_transpose(source)
                    image = image.convert("RGBA" if "A" in image.getbands() else "RGB")
                    images.append(image)
            except (UnidentifiedImageError, OSError, ValueError) as exc:
                raise HTTPException(422, f"无法读取参考图：{upload.filename}") from exc

        settings = dict(
            prompt=prompt.strip(), negative_prompt=negative_prompt.strip(), ratio=ratio,
            resolution=resolution, width=width, height=height, steps=steps,
            seed=seed, cfg=cfg, transparent=transparent,
            reference_resolution=reference_resolution,
        )
        job_id = uuid.uuid4().hex
        _jobs[job_id] = dict(
            id=job_id, status="queued", message="正在排队…", progress=0,
            created_at=datetime.now(timezone.utc).isoformat(),
        )
        threading.Thread(target=_run_job, args=(job_id, settings, images), daemon=True).start()
        return {"job_id": job_id}
    except Exception:
        for image in images:
            image.close()
        _lock.release()
        raise

