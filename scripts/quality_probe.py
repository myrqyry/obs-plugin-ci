"""Bounded, offline, dual-reference quality check for aligned OBS recordings.

This reports RGB PSNR, not perceptual VMAF. All three streams must be
frame-aligned video with matching dimensions and declared average frame rate;
no resizing or retiming is silently applied. Frame timestamps are not verified.
"""
import argparse
from contextlib import ExitStack
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import tempfile
from fractions import Fraction

try:
    import numpy as np
except ImportError:
    np = None


def probe(path):
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
         "stream=width,height,avg_frame_rate,r_frame_rate,pix_fmt,color_range,color_space,color_transfer,color_primaries",
         "-of", "json", str(path)],
        capture_output=True, text=True, check=True)
    streams = json.loads(result.stdout).get("streams", [])
    if len(streams) != 1:
        raise ValueError(f"Expected one selected video stream: {path}")
    stream = streams[0]
    width, height = stream["width"], stream["height"]
    if not (1 <= width <= 3840 and 1 <= height <= 2160 and width * height <= 8294400):
        raise ValueError(f"Video exceeds the 3840x2160 frame limit: {path}")
    try:
        fps = Fraction(stream["avg_frame_rate"])
    except (KeyError, ValueError, ZeroDivisionError) as exc:
        raise ValueError(f"Video has no declared average frame rate: {path}") from exc
    if fps <= 0:
        raise ValueError(f"Video has no declared average frame rate: {path}")
    return stream, fps


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as src:
        for chunk in iter(lambda: src.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def read_frame(stream, size):
    data = bytearray()
    while len(data) < size:
        chunk = stream.read(size - len(data))
        if not chunk:
            if data:
                raise ValueError("Truncated decoded frame")
            return None
        data.extend(chunk)
    return data


def mse(a, b):
    if np is not None:
        delta = np.subtract(np.frombuffer(a, dtype=np.uint8),
                            np.frombuffer(b, dtype=np.uint8), dtype=np.int16)
        return float(np.square(delta, dtype=np.int32).mean())
    return sum((x - y) ** 2 for x, y in zip(a, b)) / len(a)


def psnr(error):
    return None if error == 0 else round(10 * math.log10(255 * 255 / error), 6)


def rank_weighted_mse(errors):
    """Worst-to-best linear weights: 2 for worst, ~1 at median, 0 for best."""
    if not errors:
        raise ValueError("Cannot rank an empty frame sequence")
    if len(errors) == 1:
        return errors[0]
    ordered = sorted(errors, reverse=True)
    n = len(ordered)
    return sum(error * 2 * (n - 1 - i) for i, error in enumerate(ordered)) / (n * (n - 1))


def compare(source, encoder_input, encoded, max_frames=300):
    paths = [Path(p).resolve(strict=True) for p in (source, encoder_input, encoded)]
    if any(not p.is_file() or p.stat().st_size > 1024 ** 3 for p in paths):
        raise ValueError("Inputs must be local files of at most 1 GiB each")
    metadata = [probe(p) for p in paths]
    width, height = metadata[0][0]["width"], metadata[0][0]["height"]
    fps = metadata[0][1]
    if any((s["width"], s["height"], rate) != (width, height, fps) for s, rate in metadata):
        raise ValueError("All three streams must have identical dimensions and frame rate")
    frame_bytes = width * height * 3
    unique_paths = []
    role_indices = []
    for path in paths:
        index = next((i for i, existing in enumerate(unique_paths)
                      if os.path.samefile(path, existing)), None)
        if index is None:
            index = len(unique_paths)
            unique_paths.append(path)
        role_indices.append(index)
    hashes = [digest(p) for p in unique_paths]
    scores = []
    with ExitStack() as cleanup:
        processes = []
        logs = []
        for p in unique_paths:
            log = cleanup.enter_context(tempfile.TemporaryFile())
            logs.append(log)
            proc = subprocess.Popen(
                ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-xerror",
                 "-threads", "2", "-noautorotate", "-i", str(p), "-map", "0:v:0", "-an", "-sn", "-dn",
                 "-fps_mode", "passthrough", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"],
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=log)
            processes.append(proc)
            cleanup.callback(lambda process=proc: (process.kill() if process.poll() is None else None,
                                                      process.wait()))
        for index in range(max_frames + 1):
            decoded = [read_frame(proc.stdout, frame_bytes) for proc in processes]
            frames = [decoded[i] for i in role_indices]
            if all(frame is None for frame in decoded):
                break
            if any(frame is None for frame in frames):
                raise ValueError(f"Frame count mismatch at frame {index}")
            if index == max_frames:
                raise ValueError(f"Frame limit exceeded ({max_frames})")
            true_error = mse(frames[0], frames[2])
            distorted_error = mse(frames[1], frames[2])
            pre_encode_error = mse(frames[0], frames[1])
            scores.append({"frame": index, "true_psnr_db": psnr(true_error),
                           "distorted_psnr_db": psnr(distorted_error),
                           "pre_encode_psnr_db": psnr(pre_encode_error),
                           "true_mse": round(true_error, 6),
                           "distorted_mse": round(distorted_error, 6),
                           "pre_encode_mse": round(pre_encode_error, 6)})
        if not scores:
            raise ValueError("No video frames decoded")
        for proc, log in zip(processes, logs):
            proc.stdout.close()
            if proc.wait() != 0:
                log.seek(0)
                raise ValueError(f"FFmpeg decode failed: {log.read(2000).decode(errors='replace')}")
    version = subprocess.run(["ffmpeg", "-version"], capture_output=True, text=True, check=True).stdout.splitlines()[0]
    if any(digest(p) != h for p, h in zip(unique_paths, hashes)):
        raise ValueError("Input changed during quality check")
    keys = ("true", "distorted", "pre_encode")
    return {
        "schema": 1, "scope": "aligned-offline-rgb24-psnr",
        "caveat": "RGB PSNR/MSE and rank-weighted MSE are numeric diagnostics, not VMAF or perceptual quality; frame timestamps and temporal alignment are not verified.",
        "width": width, "height": height, "fps": str(fps), "frames": len(scores),
        "unique_decodes": len(unique_paths), "decoder": version,
        "metric_backend": "numpy" if np is not None else "python",
        "inputs": {role: {"sha256": hashes[role_indices[i]], "stream": metadata[i][0]}
                   for i, role in enumerate(("source", "encoder_input", "encoded"))},
        "mean_mse": {k: round(sum(s[f"{k}_mse"] for s in scores) / len(scores), 6) for k in keys},
        "rank_weighted_mse": {k: round(rank_weighted_mse([s[f"{k}_mse"] for s in scores]), 6)
                              for k in keys},
        "rank_weighting": "Worst frame weight 2, median about 1, best 0; lower MSE is better.",
        "worst_frames": {k: sorted(scores, key=lambda s: (-s[f"{k}_mse"], s["frame"]))[:5]
                         for k in keys},
        "per_frame": scores,
    }


def write_new(path, report):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = (json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n").encode()
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".quality-", delete=False) as tmp:
        temp = Path(tmp.name)
        try:
            tmp.write(payload)
            tmp.flush()
            os.fsync(tmp.fileno())
            os.link(temp, path)  # atomic publication, refuses an existing result
        finally:
            temp.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path, help="Original source/reference video")
    parser.add_argument("--encoder-input", required=True, type=Path, help="Frame-aligned video fed to the encoder")
    parser.add_argument("--encoded", required=True, type=Path, help="Recorded/encoded video")
    parser.add_argument("--output", required=True, type=Path, help="New JSON report path")
    parser.add_argument("--max-frames", type=int, default=300)
    args = parser.parse_args()
    if not 1 <= args.max_frames <= 10000:
        parser.error("--max-frames must be between 1 and 10000")
    try:
        write_new(args.output, compare(args.source, args.encoder_input, args.encoded, args.max_frames))
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        parser.exit(2, f"quality check failed: {exc}\n")


if __name__ == "__main__":
    main()
