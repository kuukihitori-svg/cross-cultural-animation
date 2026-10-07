"""Render the ten-second Earth-to-Tokyo keyframe composite with FFmpeg.

This is an animated concept composite, not continuous generated 3D footage.
Python only orchestrates FFmpeg; original AI image assets are never altered.
Usage: python render.py [--ffmpeg /path/to/ffmpeg] [--width 1920]
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parent


def find_ffmpeg(explicit):
    if explicit:
        return explicit
    if os.environ.get("FFMPEG_BINARY"):
        return os.environ["FFMPEG_BINARY"]
    if shutil.which("ffmpeg"):
        return shutil.which("ffmpeg")
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError as exc:
        raise SystemExit("FFmpeg required: pass --ffmpeg or install imageio-ffmpeg") from exc


def render(ffmpeg, width):
    height = width * 9 // 16
    if width % 16 or height % 2:
        raise SystemExit("Use a 16:9 size with even dimensions, e.g. 1920 or 1280")
    output = ROOT / ("earth-to-tokyo-v1.mp4" if width == 1920 else "preview-720p.mp4")
    assets = [ROOT / "assets" / name for name in
              ("01-earth.png", "02-japan.png", "03-tokyo.png", "04-clouds.png")]
    for asset in assets:
        if not asset.is_file():
            raise SystemExit(f"Missing asset: {asset}")
    filters = []
    # Oversampling reduces integer crop jitter in zoompan. Target coordinates
    # are chosen from the actual generated plates, not claimed GPS positions.
    stages = [
        (129, "1+5.8*pow(on/128,3)", .545, .377),
        (114, "1+2.4*pow(on/113,1.9)", .533, .542),
        (123, "1+0.36*(1-pow(1-on/122,2.3))", .505, .505),
    ]
    for i, (frames, zoom, cx, cy) in enumerate(stages):
        filters.append(
            f"[{i}:v]scale=3840:2160:flags=lanczos,"
            f"zoompan=z='{zoom}':x='iw*{cx}-iw/zoom/2':"
            f"y='ih*{cy}-ih/zoom/2':d={frames}:s={width}x{height}:fps=30,"
            f"setsar=1,format=yuv420p,settb=1/30,setpts=PTS-STARTPTS,fps=30[v{i}]"
        )
    filters += [
        "[v0][v1]xfade=transition=fade:duration=1.1:offset=3.2,fps=30[orbit]",
        "[orbit][v2]xfade=transition=fade:duration=1.1:offset=5.9[base]",
        "[3:v]format=rgba,split[cloudcolor][cloudalpha]",
    ]
    # Animate color and alpha separately so zoompan cannot discard alpha.
    cloud_zoom = "1+6*pow(clip((on-174)/70,0,1),1.3)"
    common = (f"scale=3840:2160:flags=lanczos,zoompan=z='{cloud_zoom}':"
              f"x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':d=300:"
              f"s={width}x{height}:fps=30,setsar=1,settb=1/30,setpts=PTS-STARTPTS")
    filters += [
        f"[cloudcolor]format=gbrp,{common},format=rgb24[cloudrgb]",
        f"[cloudalpha]alphaextract,{common},format=gray[cloudmask]",
        "[cloudrgb][cloudmask]alphamerge,format=rgba,"
        "fade=t=in:st=5.45:d=0.45:alpha=1,"
        "fade=t=out:st=7.25:d=0.8:alpha=1[clouds]",
        "[base][clouds]overlay=shortest=1:format=auto,format=yuv420p[v]",
    ]
    graph = ";\n".join(filters)
    cache = ROOT / ".cache"
    cache.mkdir(exist_ok=True)
    graph_file = cache / "filtergraph.txt"
    graph_file.write_text(graph, encoding="utf-8")
    cmd = [ffmpeg, "-y", "-hide_banner", "-loglevel", "warning",
           "-filter_complex_threads", "2"]
    for asset in assets:
        cmd += ["-i", str(asset)]
    cmd += ["-filter_complex_script", str(graph_file), "-map", "[v]",
            "-frames:v", "300", "-r", "30", "-an", "-c:v", "libx264",
            "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
            "-movflags", "+faststart", "-color_primaries", "bt709",
            "-color_trc", "bt709", "-colorspace", "bt709", str(output)]
    print(f"Rendering {output.name}: {width}x{height}, 300 frames", flush=True)
    log = cache / "render.log"
    with log.open("w", encoding="utf-8") as handle:
        subprocess.run(cmd, check=True, stdout=handle, stderr=handle)
    # Decode the entire video, and make review images directly from the video.
    subprocess.run([ffmpeg, "-v", "error", "-i", str(output), "-f", "null", "-"], check=True)
    for name, vf, opts in [
        ("poster.jpg", "scale=1920:1080", ["-ss", "9.0"]),
        ("contact-sheet.jpg", "fps=1,scale=480:270,tile=5x2", []),
    ]:
        subprocess.run([ffmpeg, "-y", "-v", "error", *opts, "-i", str(output),
                        "-vf", vf, "-frames:v", "1", "-q:v", "2", str(ROOT / name)], check=True)
    print(json.dumps({"output": str(output), "bytes": output.stat().st_size,
                      "frames": 300, "fps": 30, "duration_seconds": 10,
                      "audio": False, "all_frames_decode": "passed"}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--ffmpeg")
    parser.add_argument("--width", type=int, default=1920)
    args = parser.parse_args()
    render(find_ffmpeg(args.ffmpeg), args.width)
