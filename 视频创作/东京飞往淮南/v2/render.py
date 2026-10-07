"""Tokyo lift, brief left-whip, Huainan cloud descent, brief left-whip to Aegean.

16 s / 1080p60. Reuses immutable AI plates and the real last frames of Tokyo v2.
No long horizontal travel or constant full-scene blur. Source layout is artistic.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parent
PREVIOUS = ROOT.parents[1] / "地球降落东京" / "v2" / "earth-to-tokyo-v2.mp4"
OLD = ROOT.parent / "v1" / "assets"
CLOUD = ROOT.parents[1] / "地球降落东京" / "v1" / "assets" / "04-clouds.png"
FPS = 60
SIZE = (1920, 1080)
WORK = (3840, 2160)
FRAMES = 960


def smooth(p):
    p = min(1., max(0., p))
    return p*p*(3-2*p)


def ss(expr):
    p = f"clip({expr},0,1)"
    return f"pow({p},2)*(3-2*({p}))"


def camera(stage, t):
    if stage == 1:
        # Only 0.75 seconds of horizontal travel. Then stop before descending.
        pan = smooth((t-0.10)/0.75)
        descent = smooth((t-1.85)/2.45)
        return 2.65 * (8.0/2.65)**descent, .78-.48*pan, .48
    if stage == 2:
        p = min(1., max(0., t/2.55))
        return 1.02+.26*(1-(1-p)**2.3), .50, .50+.05*smooth(p)
    p = smooth(t/3.8)
    return 1.48+.10*p, .35-.005*p, .37


def perspective(z, cx, cy):
    left, right = f"W*(({cx})-0.5/({z}))", f"W*(({cx})+0.5/({z}))"
    top, bottom = f"H*(({cy})-0.5/({z}))", f"H*(({cy})+0.5/({z}))"
    return (f"perspective=x0='{left}':y0='{top}':x1='{right}':y1='{top}':"
            f"x2='{left}':y2='{bottom}':x3='{right}':y3='{bottom}':"
            "sense=source:eval=frame:interpolation=cubic")


def still(stage, seconds):
    frames = round(seconds*FPS)+1
    for n in range(frames):
        z, x, y = camera(stage, n/FPS)
        if not (0 <= x-.5/z < x+.5/z <= 1 and 0 <= y-.5/z < y+.5/z <= 1):
            raise ValueError(f"Out-of-bounds stage {stage}, frame {n}")
    t = "(on/60)"
    if stage == 1:
        pan, down = ss(f"({t}-0.10)/0.75"), ss(f"({t}-1.85)/2.45")
        z, x, y = f"2.65*pow(8.0/2.65,{down})", f".78-.48*({pan})", ".48"
    elif stage == 2:
        p = f"clip({t}/2.55,0,1)"
        z, x, y = f"1.02+.26*(1-pow(1-({p}),2.3))", ".50", f".50+.05*({ss(f'{t}/2.55')})"
    else:
        p = ss(f"{t}/3.8")
        z, x, y = f"1.48+.10*({p})", f".35-.005*({p})", ".37"
    return (f"[{stage}:v]scale={WORK[0]}:{WORK[1]}:flags=lanczos,format=yuv444p,"
            f"loop=loop={frames-1}:size=1:start=0,settb=1/60,setpts=N,"
            f"{perspective(z,x,y)},scale=1920:1080:flags=lanczos,setsar=1,"
            f"fps=60,format=yuv444p[plate{stage}]")


def bell(t, start, peak, end):
    if t < peak:
        return smooth((t-start)/(peak-start))
    return 1-smooth((t-peak)/(end-peak))


def blur_strength(t):
    return max(56*bell(t, 5.05, 5.62, 6.18),
               84*bell(t, 12.10, 12.50, 12.94))


def probe(path, expected):
    import av
    with av.open(str(path)) as container:
        stream = container.streams.video[0]
        rate = float(stream.average_rate)
        dimensions = [stream.width, stream.height]
        stamps = [float(f.pts*f.time_base) for f in container.decode(video=0)]
    if len(stamps) != expected or rate != FPS or dimensions != list(SIZE):
        raise RuntimeError(f"Invalid export: {path.name}: {len(stamps)} frames, {rate} fps, {dimensions}")
    if any(abs(b-a-1/FPS)>1e-6 for a,b in zip(stamps, stamps[1:])):
        raise RuntimeError(f"Irregular timestamps: {path.name}")
    return dict(file=path.name, frames=len(stamps), fps=rate,
                duration_seconds=round(stamps[-1]+1/FPS,6), dimensions=dimensions,
                decode_all_frames="passed", uniform_timestamps="passed",
                sha256=hashlib.sha256(path.read_bytes()).hexdigest(), bytes=path.stat().st_size)


def run(ffmpeg):
    cache = ROOT / ".cache"
    cache.mkdir(exist_ok=True)
    assets = [OLD/name for name in ("01-east-asia.png", "02-huainan-south.png", "03-olympic-aegean.png")]
    if not all(p.is_file() for p in [PREVIOUS, CLOUD, *assets]):
        raise FileNotFoundError("Earlier v1 assets, Tokyo v2 and original cloud alpha are required")
    commands = []
    for n in range(FRAMES):
        sigma = blur_strength(n/FPS)
        commands.append(f"{n/FPS:.8f} gblur@whip sigma {max(.01,sigma):.6f}, "
                        f"gblur@whip sigmaV {max(.01,sigma*.045):.6f};")
    (cache/"blur-commands.txt").write_text("\n".join(commands), encoding="utf-8")
    filters = [
        # Back out all the way to clear Japan, rather than stopping in Tokyo clouds.
        "[0:v]trim=start_frame=258:end_frame=600,reverse,settb=1/60,setpts=N,"
        "tpad=stop_mode=clone:stop_duration=0.016667,setsar=1,fps=60,format=yuv444p[departure]",
        still(1,4.00), still(2,4.80), still(3,3.80),
        "[departure][plate1]xfade=transition=fade:duration=0.55:offset=5.15,fps=60[high]",
        "[high][plate2]xfade=transition=fade:duration=1.15:offset=8.0,fps=60[landed]",
        # Camera whips left: departing station moves right, mall enters from left.
        "[landed][plate3]xfade=transition=slideright:duration=0.6:offset=12.2,fps=60[base]",
        "[4:v]format=rgba,split[cloudcolor][cloudalpha]",
    ]
    cloud_z = "1+6*pow(clip((on-24)/155,0,1),1.3)"
    common = ("scale=1920:1080:flags=lanczos,loop=loop=210:size=1:start=0,"
              f"settb=1/60,setpts=N,{perspective(cloud_z,'0.5','0.5')},setsar=1,fps=60")
    filters += [
        f"[cloudcolor]format=yuv444p,{common},format=rgb24[cloudrgb]",
        f"[cloudalpha]alphaextract,{common},format=gray[cloudmask]",
        "[cloudrgb][cloudmask]alphamerge,format=rgba,"
        "fade=t=in:st=0.10:d=0.4:alpha=1,fade=t=out:st=2.7:d=0.65:alpha=1,"
        "setpts=PTS+6.9/TB[clouds]",
        "[base][clouds]overlay=eof_action=pass:repeatlast=0:format=auto[clouded]",
        "[clouded]sendcmd=f='.cache/blur-commands.txt',"
        "gblur@whip=sigma=0.01:sigmaV=0.01:steps=3:"
        "enable='between(t,5.05,6.18)+between(t,12.10,12.94)',"
        "tpad=stop_mode=clone:stop_duration=0.1,trim=end_frame=960,"
        "settb=1/60,setpts=N,format=yuv420p[v]",
    ]
    graph = cache/"filtergraph.txt"
    graph.write_text(";\n".join(filters), encoding="utf-8")
    output = ROOT/"tokyo-to-huainan-v2.mp4"
    command = [ffmpeg, "-y", "-hide_banner", "-loglevel", "warning", "-filter_complex_threads", "4", "-i", str(PREVIOUS)]
    for asset in [*assets, CLOUD]:
        command += ["-framerate", "60", "-i", str(asset)]
    command += ["-filter_complex_script", str(graph), "-map", "[v]", "-frames:v", str(FRAMES),
                "-r", "60", "-an", "-c:v", "libx264", "-preset", "medium", "-crf", "17",
                "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-color_primaries", "bt709",
                "-color_trc", "bt709", "-colorspace", "bt709", str(output)]
    print("Rendering v2: Japan lift, brief whip, cloud descent, station, brief whip to Aegean", flush=True)
    with (cache/"render.log").open("w",encoding="utf-8") as log:
        subprocess.run(command, check=True, cwd=ROOT, stdout=log, stderr=log)
    print("Checking complete decode, timestamps, and Tokyo seam", flush=True)
    standalone = probe(output, FRAMES)
    import av
    import numpy as np
    with av.open(str(PREVIOUS)) as container:
        for frame in container.decode(video=0):
            last = frame.to_ndarray(format="rgb24")
    with av.open(str(output)) as container:
        first = next(container.decode(video=0)).to_ndarray(format="rgb24")
    seam = float(np.abs(first.astype(np.int16)-last.astype(np.int16)).mean())
    if seam > 3:
        raise RuntimeError(f"Unexpected Tokyo join error: {seam}")
    concat = cache/"concat.txt"
    concat.write_text("file '"+PREVIOUS.as_posix()+"'\nfile '"+output.as_posix()+"'\n",encoding="utf-8")
    full = ROOT/"full-route-v2.mp4"
    subprocess.run([ffmpeg,"-y","-v","error","-f","concat","-safe","0","-i",str(concat),
                    "-c","copy","-movflags","+faststart",str(full)],check=True)
    joined = probe(full, 600+FRAMES)
    for name, vf, opts in [
        ("poster.jpg","scale=1920:1080",["-ss","15.6"]),
        ("contact-sheet.jpg","fps=1,scale=480:270,tile=4x4",[]),
        ("cloud-descent.jpg","scale=1920:1080",["-ss","8.6"]),
        ("japan-overhead.jpg","scale=1920:1080",["-ss","4.95"]),
        ("station-arrival.jpg","scale=1920:1080",["-ss","11.5"]),
    ]:
        subprocess.run([ffmpeg,"-y","-v","error",*opts,"-i",str(output),"-vf",vf,
                        "-frames:v","1","-q:v","2",str(ROOT/name)],check=True)
    qa = dict(created_date="2026-10-08", method="AI plate composite with camera motion and brief whip transitions",
              standalone=standalone, joined=joined, audio=False,
              tokyo_join_mean_absolute_rgb_error=seam, camera_source_bounds="passed for every source frame without clamping",
              japan_lift="Reverse original Tokyo frames 258 through 599, reaching the Japan overhead shot",
              horizontal_camera_motion_seconds=[5.25,6.00],
              high_altitude_clear_pause_seconds=[6.18,7.0],
              cloud_descent_seconds=[7.0,10.25], station_clear_seconds=[10.55,12.10],
              station_to_aegean_whip_seconds=[12.20,12.80], aegean_clear_after_seconds=12.94,
              direction="Leftward camera movement: old station shifts right, Aegean enters from left",
              cloud_asset="Unmodified original Earth-to-Tokyo v1 alpha plate; expanding cloud aperture",
              no_long_horizontal_travel=True,
              geography="Reference-based artistic approximation, not continuous measured aerial footage")
    (ROOT/"quality-check.json").write_text(json.dumps(qa,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(qa,ensure_ascii=False),flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--ffmpeg")
    args = parser.parse_args()
    ffmpeg = args.ffmpeg or shutil.which("ffmpeg")
    if not ffmpeg:
        import imageio_ffmpeg
        ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    run(ffmpeg)
