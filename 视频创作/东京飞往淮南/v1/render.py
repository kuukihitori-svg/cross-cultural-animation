"""Tokyo -> Huainan, 12 seconds / 60 fps, plus a 22-second joined version.

The departure starts with the actual final frame of Earth-to-Tokyo v2.
New plates are generated from architectural references; movement and blur
are FFmpeg video effects. Original source stills/videos are never modified.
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
PREVIOUS = ROOT.parents[1] / "地球降落东京" / "v2" / "earth-to-tokyo-v2.mp4"
FPS = 60
SIZE = (1920,1080)
WORK = (3840,2160)


def find_ffmpeg(explicit):
    if explicit:
        return explicit
    if path := shutil.which("ffmpeg"):
        return path
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def perspective(z,cx,cy):
    left,right = f"W*(({cx})-0.5/({z}))",f"W*(({cx})+0.5/({z}))"
    top,bottom = f"H*(({cy})-0.5/({z}))",f"H*(({cy})+0.5/({z}))"
    return (f"perspective=x0='{left}':y0='{top}':x1='{right}':y1='{top}':"
            f"x2='{left}':y2='{bottom}':x3='{right}':y3='{bottom}':"
            "sense=source:eval=frame:interpolation=cubic")


def smooth(x):
    x = min(1,max(0,x))
    return x*x*(3-2*x)


def camera(stage,p):
    s = smooth(p)
    if stage == 1:
        return 2.7+1.1*s,.80-.50*s,.43+.06*s
    if stage == 2:
        e = 1-(1-p)**2
        return 1.08+.17*e,.50+.005*s,.50+.05*s
    e = 1-(1-p)**3
    return 1.04+.14*e,.50+.015*s,.50


def still_stage(stage,duration):
    frames = round(duration*FPS)+1
    for n in range(frames):
        z,x,y = camera(stage,n/(frames-1))
        if not (0 <= x-.5/z <= x+.5/z <= 1 and 0 <= y-.5/z <= y+.5/z <= 1):
            raise ValueError(f"Camera outside source, stage {stage}, frame {n}")
    p=f"clip(on/{frames-1},0,1)"
    s=f"pow({p},2)*(3-2*({p}))"
    if stage==1:
        z,cx,cy=f"2.7+1.1*({s})",f"0.80-0.50*({s})",f"0.43+0.06*({s})"
    elif stage==2:
        z,cx,cy=f"1.08+0.17*(1-pow(1-({p}),2))",f"0.50+0.005*({s})",f"0.50+0.05*({s})"
    else:
        z,cx,cy=f"1.04+0.14*(1-pow(1-({p}),3))",f"0.50+0.015*({s})","0.50"
    return (f"[{stage}:v]scale={WORK[0]}:{WORK[1]}:flags=lanczos,format=yuv444p,"
            f"loop=loop={frames-1}:size=1:start=0,settb=1/{FPS},setpts=N,"
            f"{perspective(z,cx,cy)},scale={SIZE[0]}:{SIZE[1]}:flags=lanczos,"
            f"setsar=1,fps={FPS},format=yuv444p[plate{stage}]")


def blur_strength(t):
    long_flight = smooth((t-2.05)/1.50)*(1-smooth((t-5.9)/1.80))
    local_flight = smooth((t-8.45)/.40)*(1-smooth((t-9.0)/.60))
    return max(55*long_flight,42*local_flight)


def probe(path,expected):
    import av
    with av.open(str(path)) as container:
        stream=container.streams.video[0]
        rate=float(stream.average_rate)
        dimensions=[stream.width,stream.height]
        stamps=[float(f.pts*f.time_base) for f in container.decode(video=0)]
    if len(stamps)!=expected or rate!=FPS or dimensions!=list(SIZE):
        raise RuntimeError(f"Wrong export {path.name}: frames={len(stamps)}, fps={rate}, size={dimensions}")
    if any(abs(b-a-1/FPS)>1e-6 for a,b in zip(stamps,stamps[1:])):
        raise RuntimeError(f"Irregular timestamp in {path.name}")
    return {"file":path.name,"frames":len(stamps),"fps":rate,
            "duration_seconds":round(stamps[-1]+1/rate,6),"dimensions":dimensions,
            "decode_all_frames":"passed","uniform_timestamps":"passed",
            "sha256":hashlib.sha256(path.read_bytes()).hexdigest(),"bytes":path.stat().st_size}


def render(ffmpeg):
    cache=ROOT/".cache"
    cache.mkdir(exist_ok=True)
    assets=[ROOT/"assets"/name for name in
            ("01-east-asia.png","02-huainan-south.png","03-olympic-aegean.png")]
    if not PREVIOUS.is_file() or not all(p.is_file() for p in assets):
        raise FileNotFoundError("Previous v2 clip and the three generated assets are required")
    # Runtime commands smoothly ramp directional blur, while unblurred start
    # and end preserve the Tokyo join and recognizable Huainan landmarks.
    commands=[]
    for n in range(720):
        t=n/FPS
        sigma=blur_strength(t)
        commands.append(f"{t:.8f} gblur@flight sigma {max(.01,sigma):.6f}, "
                        f"gblur@flight sigmaV {max(.01,sigma*.065):.6f};")
    (cache/"blur-commands.txt").write_text("\n".join(commands),encoding="utf-8")
    filters=[
        "[0:v]trim=start_frame=384:end_frame=600,reverse,settb=1/60,setpts=N,"
        "tpad=stop_mode=clone:stop_duration=0.016667,setsar=1,fps=60,format=yuv444p[departure]",
        still_stage(1,4.8),still_stage(2,3.0),still_stage(3,3.4),
        "[departure][plate1]xfade=transition=fade:duration=0.8:offset=2.8,fps=60[transit]",
        "[transit][plate2]xfade=transition=fade:duration=1.1:offset=6.5,fps=60[station]",
        "[station][plate3]xfade=transition=fade:duration=0.9:offset=8.6,fps=60[base]",
        "[base]sendcmd=f='.cache/blur-commands.txt',"
        "gblur@flight=sigma=0.01:sigmaV=0.01:steps=3:"
        "enable='between(t,2.05,7.7)+between(t,8.45,9.6)',"
        "tpad=stop_mode=clone:stop_duration=0.1,trim=end_frame=720,"
        "settb=1/60,setpts=N,format=yuv420p[v]",
    ]
    (cache/"filtergraph.txt").write_text(";\n".join(filters),encoding="utf-8")
    output=ROOT/"tokyo-to-huainan-v1.mp4"
    command=[ffmpeg,"-y","-hide_banner","-loglevel","warning","-filter_complex_threads","4",
             "-i",str(PREVIOUS)]
    for asset in assets:
        command += ["-framerate","60","-i",str(asset)]
    command += ["-filter_complex_script",str(cache/"filtergraph.txt"),"-map","[v]",
                "-frames:v","720","-r","60","-an","-c:v","libx264","-preset","medium",
                "-crf","17","-pix_fmt","yuv420p","-movflags","+faststart",
                "-color_primaries","bt709","-color_trc","bt709","-colorspace","bt709",str(output)]
    print("Rendering Tokyo -> Huainan: 12 seconds, 1080p60, animated directional blur",flush=True)
    with (cache/"render.log").open("w",encoding="utf-8") as log:
        subprocess.run(command,check=True,cwd=ROOT,stdout=log,stderr=log)
    print("Rendering complete; verifying frames and Tokyo join",flush=True)
    standalone=probe(output,720)
    import av
    import numpy as np
    with av.open(str(PREVIOUS)) as container:
        for frame in container.decode(video=0):
            last=frame.to_ndarray(format="rgb24")
    with av.open(str(output)) as container:
        first=next(container.decode(video=0)).to_ndarray(format="rgb24")
    seam_error=float(np.abs(first.astype(np.int16)-last.astype(np.int16)).mean())
    if seam_error>3:
        raise RuntimeError(f"Tokyo seam differs unexpectedly: mean RGB error {seam_error}")
    concat=cache/"concat.txt"
    concat.write_text("file '"+PREVIOUS.as_posix()+"'\nfile '"+output.as_posix()+"'\n",encoding="utf-8")
    full=ROOT/"full-route-v1.mp4"
    subprocess.run([ffmpeg,"-y","-v","error","-f","concat","-safe","0","-i",str(concat),
                    "-c","copy","-movflags","+faststart",str(full)],check=True)
    joined=probe(full,1320)
    for name,vf,options in [
        ("poster.jpg","scale=1920:1080",["-ss","10.8"]),
        ("contact-sheet.jpg","fps=1,scale=480:270,tile=6x2",[]),
        ("motion-blur.jpg","scale=1920:1080",["-ss","4.8"]),
    ]:
        subprocess.run([ffmpeg,"-y","-v","error",*options,"-i",str(output),"-vf",vf,
                        "-frames:v","1","-q:v","2",str(ROOT/name)],check=True)
    qa={"created_date":"2026-10-08","method":"AI reference-based keyframe video composite",
        "standalone":standalone,"joined":joined,"audio":False,
        "tokyo_join_mean_absolute_rgb_error":seam_error,
        "tokyo_join_source_sha256":hashlib.sha256(PREVIOUS.read_bytes()).hexdigest(),
        "departure":"Actual final 216 frames of the previous Tokyo clip in reverse order",
        "motion_blur":{"method":"Time-varying horizontal Gaussian directional blur during actual camera movement",
                       "max_horizontal_sigma_px":55,"max_vertical_sigma_px":3.575,
                       "clear_before_seconds":2.05,"clear_after_seconds":9.6},
        "geography":"Destination buildings reference supplied public photographs; aerial layout and transit terrain are artistic approximations"}
    (ROOT/"quality-check.json").write_text(json.dumps(qa,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(qa,ensure_ascii=False),flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--ffmpeg")
    args=parser.parse_args()
    render(find_ffmpeg(args.ffmpeg))
