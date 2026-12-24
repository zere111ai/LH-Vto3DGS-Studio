"""Local video -> COLMAP -> Brush CLI. Each run gets a new directory."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

import cv2
import numpy as np

BASE = Path(__file__).resolve().parent
TOOLS = Path(os.getenv("LH_TOOLS", BASE / "tools")).resolve()
PROJECTS = Path(os.getenv("LH_PROJECTS", BASE / "projects")).resolve()
BRUSH = TOOLS / "brush/brush_app.exe"
COLMAP = TOOLS / "colmap/bin/colmap.exe"
BIREF = Path(os.getenv("LH_BIREF", BASE / "weights")).resolve()
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def parse_config(data):
    raw = str(data["video"]).strip().strip('"')
    if raw.startswith(("\\\\", "//")):
        raise ValueError("请使用本机视频文件")
    video = Path(raw).expanduser().resolve()
    if video.suffix.lower() not in {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v"} or not video.is_file():
        raise ValueError("找不到本地视频，或扩展名不支持")
    result = {"video": str(video), "mask": data.get("mask") is True}
    for name, low, high in [("frames", 12, 480), ("resolution", 480, 4320),
                            ("steps", 100, 100000), ("limit", 10000, 3000000)]:
        val = int(data[name])
        if not low <= val <= high:
            raise ValueError(f"{name} 应在 {low} 到 {high} 之间")
        result[name] = val
    factor = float(data.get("focal", 2.5))
    if not .3 <= factor <= 8:
        raise ValueError("焦距系数应在 0.3 到 8 之间")
    result["focal"] = factor
    for exe in [BRUSH, COLMAP]:
        if not exe.is_file():
            raise ValueError(f"未找到 {exe}，请先运行安装脚本")
    if result["mask"] and not (BIREF / "BiRefNet_lite/model.safetensors").is_file():
        raise ValueError("未配置 BiRefNet_lite，请关闭抠图或设置 LH_BIREF")
    return result


def sample(video, count, resolution, folder):
    cap = cv2.VideoCapture(video)
    try:
        n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        if n < count:
            raise ValueError(f"视频只有 {n} 帧或无法解码，请降低视角数或转码")
        indices = {i*n//count: i for i in range(count)}
        for i in range(max(indices)+1):
            if not cap.grab():
                raise ValueError(f"无法读取第 {i} 帧，请检查视频时长或转码")
            if i not in indices:
                continue
            ok, img = cap.retrieve()
            if not ok:
                raise ValueError(f"解码失败 {i}")
            h, w = img.shape[:2]
            ratio = min(1, resolution/max(h, w))
            if ratio < 1:
                img = cv2.resize(img, (round(w*ratio), round(h*ratio)), interpolation=cv2.INTER_AREA)
            name = f"{indices[i]:04}.png"
            cv2.imencode(".png", img, [cv2.IMWRITE_PNG_COMPRESSION, 1])[1].tofile(str(folder/name))
            if indices[i] % 8 == 0:
                print(f"抽帧 {indices[i]+1}/{count}", flush=True)
    finally:
        cap.release()


def matte(src, dst):
    # Import only operator-configured local model code. No remote code downloads.
    os.environ["HF_HUB_OFFLINE"] = "1"
    import torch
    from safetensors.torch import load_file
    sys.path.insert(0, str(BIREF))
    from BiRefNet_lite.birefnet import BiRefNet
    model = BiRefNet(bb_pretrained=False)
    model.load_state_dict(load_file(str(BIREF / "BiRefNet_lite/model.safetensors")))
    model.eval().cuda().half()
    dst.mkdir()
    with torch.inference_mode():
        for i, f in enumerate(sorted(src.glob("*.png"))):
            img = cv2.imdecode(np.fromfile(str(f), np.uint8), 1)
            x = cv2.resize(img, (1024, 1024))[:, :, ::-1]/255.
            x = (x - [.485, .456, .406])/[.229, .224, .225]
            batch = torch.tensor(x.transpose(2, 0, 1)[None], device="cuda", dtype=torch.float16)
            mask = model(batch)[-1].float().sigmoid().cpu().numpy().squeeze()
            alpha = cv2.resize(mask, img.shape[1::-1])
            rgba = np.dstack([img, (alpha*255).astype("uint8")])
            cv2.imencode(".png", rgba, [cv2.IMWRITE_PNG_COMPRESSION, 1])[1].tofile(str(dst/f.name))
            if i % 8 == 0:
                print(f"人物抠图 {i+1}", flush=True)


def run(cfg, job):
    def stage(label, *args):
        print(f"\n>>> {label}", flush=True)
        proc = subprocess.run([str(a) for a in args], cwd=job, creationflags=NO_WINDOW,
                              stdout=sys.stdout, stderr=sys.stderr)
        if proc.returncode:
            raise RuntimeError(f"{label}失败，退出码 {proc.returncode}，请查看项目同名 .log 文件")

    started = time.monotonic()
    job.mkdir(parents=True, exist_ok=False)
    (job/"config.json").write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf8")
    data = job/"dataset"
    images = data/"images"
    src = job/"original" if cfg["mask"] else images
    src.mkdir(parents=True)
    (job/"candidates").mkdir()
    (job/"models").mkdir()
    print(">>> 视频抽帧", flush=True)
    sample(cfg["video"], cfg["frames"], cfg["resolution"], src)
    db = ["--database_path", "database.db"]
    paths = [*db, "--image_path", src]
    stage("特征提取", COLMAP, "feature_extractor", *paths, "--ImageReader.single_camera", 1,
          "--ImageReader.camera_model", "SIMPLE_PINHOLE", "--ImageReader.default_focal_length_factor", cfg["focal"])
    stage("视角匹配", COLMAP, "exhaustive_matcher" if cfg["frames"] <= 24 else "sequential_matcher", *db)
    stage("相机求解", COLMAP, "mapper", *paths, "--output_path", "candidates",
          "--Mapper.ba_refine_focal_length", 0)
    candidates = []
    for model in (job/"candidates").glob("*/images.bin"):
        with model.open("rb") as file:
            candidates.append((int.from_bytes(file.read(8), "little"), model.parent))
    registered, best = max(candidates, default=(0, None))
    print(f"注册视角 {registered}/{cfg['frames']}", flush=True)
    if registered < cfg["frames"]*.8:
        raise ValueError("单个重建注册不足 80%，请检查环绕连续性、背景和人物运动")
    shutil.copytree(best, data/"sparse/0")
    if cfg["mask"]:
        stage("人物抠图", sys.executable, "-X", "utf8", "-u", Path(__file__).resolve(), "--matte", src, images)
    steps = cfg["steps"]
    train_start = time.monotonic()
    stage("Brush 训练", BRUSH, data, "--max-resolution", cfg["resolution"], "--total-steps", steps,
          "--refine-every", 100, "--growth-stop-iter", steps*3//4, "--max-splats", cfg["limit"],
          "--export-every", min(5000, max(100, steps//4)), "--export-path", job/"models")
    final = latest(job)
    if not final or iteration(final) != steps:
        raise RuntimeError("未找到目标步数的 PLY")
    print(f">>> 完成 · 训练 {time.monotonic()-train_start:.1f}s · 总计 {time.monotonic()-started:.1f}s")


def iteration(path):
    return int(path.stem.split("_")[-1])


def latest(job):
    files = [p for p in (job/"models").glob("export_*.ply") if re.fullmatch(r"export_\d+", p.stem)]
    return max(files, key=iteration, default=None)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--matte", nargs=2, type=Path)
    parser.add_argument("--config", type=Path)
    parser.add_argument("--job", type=Path)
    args = parser.parse_args()
    if args.matte:
        matte(*args.matte)
    elif args.config and args.job:
        run(parse_config(json.loads(args.config.read_text(encoding="utf8"))), args.job.resolve())
    else:
        parser.error("需要 --config 和 --job")
