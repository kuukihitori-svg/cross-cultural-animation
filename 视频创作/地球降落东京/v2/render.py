"""Render v2: larger opening, continuous subpixel camera, exact 60 fps.

The original image plates are reused unmodified from ../v1/assets.
Camera sampling uses FFmpeg perspective instead of integer zoompan crops.
Reference: https://ffmpeg.org/ffmpeg-filters.html#perspective
"""
from __future__ import annotations
import argparse
import hashlib
import json
import math
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parent
ASSETS = ROOT.parent / "v1" / "assets"
FPS = 60
WIDTH, HEIGHT = 1920, 1080
WORK_WIDTH, WORK_HEIGHT = 4096, 2304


def ffmpeg_path(explicit):
    if explicit:
        return explicit
    if found := shutil.which("ffmpeg"):
        return found
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def perspective(z, cx, cy):
    left = f"W*(({cx})-0.5/({z}))"
    right = f"W*(({cx})+0.5/({z}))"
    top = f"H*(({cy})-0.5/({z}))"
    bottom = f"H*(({cy})+0.5/({z}))"
    return (f"perspective=x0='{left}':y0='{top}':x1='{right}':y1='{top}':"
            f"x2='{left}':y2='{bottom}':x3='{right}':y3='{bottom}':"
            "sense=source:eval=frame:interpolation=cubic")


def camera_values(index, p):
    smooth = p*p*(3-2*p)
    if index == 0:
        zoom = 1.10*math.exp(math.log(6.8/1.10)*(.20*p+.80*p*p))
        target = (.545, .377)
    elif index == 1:
        zoom = 1.03*math.exp(math.log(3.4/1.03)*(.45*p+.55*p*p))
        target = (.533, .542)
    else:
        zoom = 1.02+.34*(1-(1-p)**2.3)
        target = (.505, .505)
    return zoom, .5+(target[0]-.5)*smooth, .5+(target[1]-.5)*smooth


def stage_filter(index, duration):
    frames = round(duration*FPS)+1  # Preserve the endpoint across xfade.
    p = f"clip(on/{frames-1},0,1)"
    smooth = f"pow({p},2)*(3-2*({p}))"
    if index == 0:
        z = f"1.10*exp(log(6.8/1.10)*(0.20*({p})+0.80*pow({p},2)))"
        target = (.545, .377)
    elif index == 1:
        z = f"1.03*exp(log(3.4/1.03)*(0.45*({p})+0.55*pow({p},2)))"
        target = (.533, .542)
    else:
        z = f"1.02+0.34*(1-pow(1-({p}),2.3))"
        target = (.505, .505)
    cx = f"0.5+({target[0]}-0.5)*({smooth})"
    cy = f"0.5+({target[1]}-0.5)*({smooth})"
    # Check the actual intended source rectangle before rendering. There is no
    # edge clamp; all four corners remain strictly inside the original plate.
    for frame in range(frames):
        zoom, x, y = camera_values(index, frame/(frames-1))
        if not (0 <= x-.5/zoom < x+.5/zoom <= 1 and
                0 <= y-.5/zoom < y+.5/zoom <= 1):
            raise ValueError(f"Camera leaves source: stage {index}, frame {frame}")
    return (f"[{index}:v]scale={WORK_WIDTH}:{WORK_HEIGHT}:flags=lanczos,format=yuv444p,"
            f"loop=loop={frames-1}:size=1:start=0,settb=1/{FPS},setpts=N,"
            f"{perspective(z,cx,cy)},scale={WIDTH}:{HEIGHT}:flags=lanczos,"
            f"setsar=1,fps={FPS},format=yuv444p[v{index}]")


def render(ffmpeg):
    output = ROOT / "earth-to-tokyo-v2.mp4"
    cache = ROOT / ".cache"
    cache.mkdir(exist_ok=True)
    assets = [ASSETS / name for name in
              ("01-earth.png", "02-japan.png", "03-tokyo.png", "04-clouds.png")]
    if not all(p.is_file() for p in assets):
        raise FileNotFoundError("Original plates in ../v1/assets are required")
    filters = [stage_filter(i, duration) for i, duration in enumerate((4.3, 3.8, 4.1))]
    filters += [
        "[v0][v1]xfade=transition=fade:duration=1.1:offset=3.2,fps=60[orbit]",
        "[orbit][v2]xfade=transition=fade:duration=1.1:offset=5.9,fps=60[base]",
        "[3:v]format=rgba,split[cloudcolor][cloudalpha]",
    ]
    cloud_z = "1+6*pow(clip((on-33)/140,0,1),1.3)"
    common = (f"scale={WIDTH}:{HEIGHT}:flags=lanczos,loop=loop=180:size=1:start=0,"
              f"settb=1/{FPS},setpts=N,{perspective(cloud_z,'0.5','0.5')},"
              f"setsar=1,fps={FPS}")
    filters += [
        f"[cloudcolor]format=yuv444p,{common},format=rgb24[cloudrgb]",
        f"[cloudalpha]alphaextract,{common},format=gray[cloudmask]",
        "[cloudrgb][cloudmask]alphamerge,format=rgba,"
        "fade=t=in:st=0.2:d=0.45:alpha=1,fade=t=out:st=2:d=0.8:alpha=1,"
        "setpts=PTS+5.25/TB[clouds]",
        "[base][clouds]overlay=eof_action=pass:repeatlast=0:format=auto,"
        "tpad=stop_mode=clone:stop_duration=0.1,trim=end_frame=600,"
        "settb=1/60,setpts=N,format=yuv420p[v]",
    ]
    graph_file = cache / "filtergraph.txt"
    graph_file.write_text(";\n".join(filters), encoding="utf-8")
    command = [ffmpeg, "-y", "-hide_banner", "-loglevel", "warning",
               "-filter_complex_threads", "4"]
    for asset in assets:
        command += ["-framerate", str(FPS), "-i", str(asset)]
    command += ["-filter_complex_script", str(graph_file), "-map", "[v]",
                "-frames:v", "600", "-r", "60", "-an", "-c:v", "libx264",
                "-preset", "medium", "-crf", "17", "-pix_fmt", "yuv420p",
                "-movflags", "+faststart", "-color_primaries", "bt709",
                "-color_trc", "bt709", "-colorspace", "bt709", str(output)]
    print("Rendering v2: 4096x2304 working canvas, 1920x1080 output, 60fps", flush=True)
    with (cache / "render.log").open("w", encoding="utf-8") as log:
        subprocess.run(command, check=True, stdout=log, stderr=log)
    import av
    with av.open(str(output)) as container:
        stream = container.streams.video[0]
        rate = float(stream.average_rate)
        stamps = [float(frame.pts * frame.time_base) for frame in container.decode(video=0)]
        dimensions = [stream.width, stream.height]
    if len(stamps) != 600 or rate != 60 or dimensions != [1920,1080]:
        raise RuntimeError(f"Unexpected output: {len(stamps)} frames, {rate} fps, {dimensions}")
    if any(abs((b-a)-1/60) > 1e-6 for a,b in zip(stamps, stamps[1:])):
        raise RuntimeError("Nonuniform output timestamps")
    qa = {"created_date":"2026-10-08", "actual_decoded_frames":len(stamps),
          "duration_seconds":stamps[-1]+1/rate, "fps":rate, "dimensions":dimensions,
          "audio":False, "all_frames_decode":"passed", "pts_uniform":"passed",
          "camera_source_bounds":"passed for all stage frames, without clamping",
          "working_canvas":[WORK_WIDTH,WORK_HEIGHT], "native_plate_size":[1672,941],
          "opening_zoom_relative_to_v1":1.10,
          "source_images":"Unchanged v1 assets; working-canvas enlargement is interpolation, not new detail",
          "motion_method":"Per-frame floating-point perspective source corners, cubic sampling",
          "video_sha256":hashlib.sha256(output.read_bytes()).hexdigest()}
    (ROOT / "quality-check.json").write_text(json.dumps(qa,ensure_ascii=False,indent=2),encoding="utf-8")
    for name, vf, opts in [
        ("poster.jpg", "scale=1920:1080", ["-ss","0"]),
        ("contact-sheet.jpg", "fps=1,scale=480:270,tile=5x2", []),
    ]:
        subprocess.run([ffmpeg,"-y","-v","error",*opts,"-i",str(output),
                        "-vf",vf,"-frames:v","1","-q:v","2",str(ROOT/name)],check=True)
    print(json.dumps(qa,ensure_ascii=False),flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--ffmpeg")
    args = parser.parse_args()
    render(ffmpeg_path(args.ffmpeg))
