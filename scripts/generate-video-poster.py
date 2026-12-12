#!/usr/bin/env python3
"""
Generate a poster image from a visually clear frame near the 2-second mark
of the LedgerLens showcase video.

Uses `ffmpeg` when available on PATH, and falls back to OpenCV (`cv2`) + Pillow.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path


def extract_with_ffmpeg(video_path: Path, poster_path: Path, timestamp_sec: float) -> bool:
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        return False

    cmd = [
        ffmpeg_bin,
        "-y",
        "-ss",
        f"{timestamp_sec:.2f}",
        "-i",
        str(video_path),
        "-frames:v",
        "1",
        "-q:v",
        "2",
        str(poster_path),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    return result.returncode == 0 and poster_path.exists() and poster_path.stat().st_size > 0


def extract_with_opencv(video_path: Path, poster_path: Path, target_sec: float) -> tuple[int, int, float]:
    import cv2  # type: ignore

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise RuntimeError(f"Failed to open video: {video_path}")

    try:
        fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
        frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        duration = frame_count / fps if fps > 0 and frame_count > 0 else 0.0

        # Sample candidate timestamps near the 2-second mark to avoid blank/fade frames.
        candidates = [target_sec, 1.5, 2.5, 3.0, 4.0, 1.0, 0.5]
        if duration > 0:
            candidates = [min(max(0.1, t), max(0.1, duration - 0.2)) for t in candidates]

        best_frame = None
        best_score = -1.0
        best_time = target_sec

        for t in candidates:
            cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000.0)
            ok, frame = cap.read()
            if not ok or frame is None:
                continue

            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            brightness = float(gray.mean())
            sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())
            # Penalize near-black or washed-out frames, reward detail + proximity to target_sec.
            brightness_ok = 1.0 if 25.0 <= brightness <= 235.0 else 0.2
            proximity = 1.0 / (1.0 + abs(t - target_sec))
            score = sharpness * brightness_ok * (0.7 + 0.3 * proximity)

            if score > best_score:
                best_score = score
                best_frame = frame
                best_time = t

        if best_frame is None:
            cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
            ok, best_frame = cap.read()
            if not ok or best_frame is None:
                raise RuntimeError("Could not decode any frame from video.")
            best_time = 0.0

        poster_path.parent.mkdir(parents=True, exist_ok=True)
        encode_ok = cv2.imwrite(
            str(poster_path),
            best_frame,
            [int(cv2.IMWRITE_JPEG_QUALITY), 90],
        )
        if not encode_ok:
            raise RuntimeError(f"Failed to write poster image: {poster_path}")

        height, width = best_frame.shape[:2]
        return width, height, best_time
    finally:
        cap.release()


def main() -> int:
    repo_root = Path(__file__).resolve().parent.parent
    default_video = repo_root / "frontend" / "public" / "media" / "ledgerlens-showcase.mp4"
    default_poster = repo_root / "frontend" / "public" / "media" / "ledgerlens-showcase-poster.jpg"

    parser = argparse.ArgumentParser(description="Extract poster image from showcase video.")
    parser.add_argument("--input", type=Path, default=default_video, help="Source video path")
    parser.add_argument("--output", type=Path, default=default_poster, help="Output poster path")
    parser.add_argument("--time", type=float, default=2.0, help="Target timestamp in seconds")
    args = parser.parse_args()

    if not args.input.exists():
        print(f"Error: source video not found: {args.input}", file=sys.stderr)
        return 1

    if extract_with_ffmpeg(args.input, args.output, args.time):
        print(f"Poster generated via ffmpeg at ~{args.time:.2f}s -> {args.output}")
        return 0

    try:
        width, height, chosen_time = extract_with_opencv(args.input, args.output, args.time)
        print(
            f"Poster generated via OpenCV at {chosen_time:.2f}s "
            f"({width}x{height}) -> {args.output}"
        )
        return 0
    except Exception as exc:
        print(f"Error generating poster: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
