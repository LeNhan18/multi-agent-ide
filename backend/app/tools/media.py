"""Video and sound with FFmpeg: cut, join, crop, shrink, change format, take out the sound, make a GIF or a picture.

An assistant names what it wants from a fixed list; it never writes the command itself.
"""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError

VIDEO = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v", ".wmv", ".flv", ".mpg", ".mpeg", ".ts", ".3gp"}
SOUND = {".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac", ".opus", ".wma"}
MEDIA = VIDEO | SOUND | {".gif"}
OUTPUT = {".mp4", ".webm", ".mov", ".gif", ".mp3", ".wav", ".m4a", ".jpg", ".png"}
TIMEOUT = 900
# Only real media, read from this computer: a playlist dressed up as a video could otherwise pull in other files or addresses
_SAFE = ["-protocol_whitelist", "file,pipe", "-format_whitelist",
         "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,avi,mp3,wav,ogg,flac,aac,gif,asf,flv,mpegts,mpeg,mpegvideo,h264,png_pipe,jpeg_pipe,srt"]
_TIME = re.compile(r"(?:(\d{1,2}):)?(?:(\d{1,3}):)?(\d{1,5}(?:\.\d{1,3})?)\Z")
_SHAPES = {"9:16": (9, 16), "1:1": (1, 1), "16:9": (16, 9), "4:5": (4, 5)}


class MediaError(ValueError):
    """The message is shown to the user and to the assistant."""


class Info(BaseModel):
    seconds: float = 0
    width: int = 0
    height: int = 0
    sound: bool = False
    text: str = ""


class Options(BaseModel):
    model_config = ConfigDict(extra="forbid")
    start: str | float | None = None
    end: str | float | None = None
    crop: str | None = None
    width: int | None = Field(default=None, ge=16, le=7680)
    speed: float | None = Field(default=None, ge=0.25, le=8)
    volume: float | None = Field(default=None, ge=0, le=5)
    mute: bool = False
    size: str = Field(default="normal", pattern="^(small|normal|high)$")


def ffmpeg() -> str:
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except (ImportError, RuntimeError):
        if found := shutil.which("ffmpeg"):
            return found
    raise MediaError("Chưa cài FFmpeg. Hãy đóng AI Office rồi chạy lại run.bat.")


def _run(args: list[str], cwd: Path | None = None) -> tuple[int, str]:
    try:
        done = subprocess.run([ffmpeg(), "-hide_banner", "-nostdin", *args], cwd=cwd, capture_output=True, timeout=TIMEOUT,
                              creationflags=0x08000000 if sys.platform == "win32" else 0)  # no console window
    except subprocess.TimeoutExpired as exc:
        raise MediaError("Tệp quá nặng nên làm hơn 15 phút chưa xong. Hãy cắt ngắn bớt rồi thử lại.") from exc
    return done.returncode, done.stderr.decode("utf-8", "replace")


def seconds(value: str | float) -> float:
    match = _TIME.match(str(value).strip())
    if not match:
        raise MediaError(f"Thời điểm {value} chưa đúng. Viết như 75, 1:15 hoặc 0:01:15.5.")
    first, second, last = match.groups()
    if second is None:
        first, second = None, first
    return int(first or 0) * 3600 + int(second or 0) * 60 + float(last)


def info(path: Path) -> Info:
    _, out = _run([*_SAFE, "-i", str(path)])
    streams = re.findall(r"Stream #\S+.*?: (Video|Audio): (.+)", out)
    if not streams:
        raise MediaError(f"{path.name} không phải video hay âm thanh đọc được.")
    length = re.search(r"Duration: (\d+):(\d+):([\d.]+)", out)
    video = next((text for kind, text in streams if kind == "Video" and "attached pic" not in text), "")
    size = re.search(r"\b(\d{2,5})x(\d{2,5})\b", video)
    width, height = (int(size[1]), int(size[2])) if size else (0, 0)
    if re.search(r"rotation of -?(?:90|270)|rotate\s*:\s*(?:90|270)", out):  # phones store upright video lying down
        width, height = height, width
    total = int(length[1]) * 3600 + int(length[2]) * 60 + float(length[3]) if length else 0
    lines = [f"{path.name}: {total:.1f} giây, {path.stat().st_size / 1_000_000:.1f} MB"]
    if video:
        fps = re.search(r"([\d.]+) fps", video)
        lines.append(f"Hình: {width}x{height}, {video.split()[0].strip(',')}" + (f", {fps[1]} hình/giây" if fps else ""))
    lines += [f"Tiếng: {text.split(',')[0]}" for kind, text in streams if kind == "Audio"] or ["Không có tiếng"]
    return Info(seconds=total, width=width, height=height, sound=any(kind == "Audio" for kind, _ in streams), text="\n".join(lines))


def make(sources: list[Path], target: Path, options: dict | None = None, subtitles: Path | None = None) -> str:
    """Write ``target`` from one file, or from several joined in order."""
    kind = target.suffix.lower()
    if kind not in OUTPUT:
        raise MediaError(f"Chỉ xuất được {', '.join(sorted(OUTPUT))}.")
    if not 1 <= len(sources) <= 20:
        raise MediaError("Chọn từ 1 tới 20 tệp.")
    try:
        want = Options.model_validate(options or {})
    except ValidationError as exc:
        raise MediaError(f"Tùy chọn {'.'.join(map(str, exc.errors()[0]['loc']))} chưa đúng. Dùng được: {', '.join(Options.model_fields)}.") from exc
    if want.crop and want.crop not in _SHAPES:
        raise MediaError(f"Khung hình dùng được: {', '.join(_SHAPES)}.")
    facts = [info(s) for s in sources]
    picture, only_sound = all(f.width for f in facts), kind in (".mp3", ".wav", ".m4a")
    if not picture and not only_sound:
        raise MediaError("Tệp nguồn không có hình nên chỉ xuất được mp3, wav hoặc m4a.")
    keep_sound = not want.mute and kind not in (".gif", ".jpg", ".png") and any(f.sound for f in facts)
    if only_sound and not keep_sound:
        raise MediaError("Tệp nguồn không có tiếng.")
    begin = seconds(want.start) if want.start is not None else 0
    stop = seconds(want.end) if want.end is not None else None
    total = sum(f.seconds for f in facts)
    if stop is not None and stop <= begin or total and begin >= total:
        raise MediaError(f"Đoạn cần cắt nằm ngoài tệp, tệp dài {total:.1f} giây.")

    args: list[str] = ["-y"]
    one = len(sources) == 1
    for source in sources:
        args += [*(["-ss", f"{begin:.3f}"] if one and begin else []), *_SAFE, "-i", str(source)]
    graph, w, h = [], facts[0].width // 2 * 2, facts[0].height // 2 * 2
    if one:
        v, a = "[0:v:0]", "[0:a:0]"
        trim = f"trim=duration={stop - begin:.3f},setpts=PTS-STARTPTS," if stop is not None else ""
        cut = f"atrim=duration={stop - begin:.3f},asetpts=PTS-STARTPTS," if stop is not None else ""
    else:  # clips of different shapes are fitted into the first one's
        for n, fact in enumerate(facts):
            if not only_sound:
                graph.append(f"[{n}:v:0]scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=30,format=yuv420p[v{n}]")
            if keep_sound:
                graph.append((f"[{n}:a:0]" if fact.sound else f"anullsrc=r=48000:cl=stereo:d={max(fact.seconds, 0.1):.3f},") + f"aresample=48000,aformat=channel_layouts=stereo[a{n}]")
        parts = "".join(("" if only_sound else f"[v{n}]") + (f"[a{n}]" if keep_sound else "") for n in range(len(facts)))
        graph.append(f"{parts}concat=n={len(facts)}:v={int(not only_sound)}:a={int(keep_sound)}" + ("" if only_sound else "[jv]") + ("[ja]" if keep_sound else ""))
        v, a = "[jv]", "[ja]"
        until = f":end={stop:.3f}" if stop is not None else ""
        trim, cut = (f"trim=start={begin:.3f}{until},setpts=PTS-STARTPTS,", f"atrim=start={begin:.3f}{until},asetpts=PTS-STARTPTS,") if begin or until else ("", "")
    if not only_sound:
        steps = [trim.rstrip(",")] if trim else []
        if want.crop:
            x, y = _SHAPES[want.crop]
            steps.append(f"crop=w='min(iw,ih*{x}/{y})':h='min(ih,iw*{y}/{x})'")
        if subtitles:
            steps.append("subtitles=f=phude.srt")
        if want.speed and want.speed != 1:
            steps.append(f"setpts=PTS/{want.speed}")
        if kind == ".gif":
            steps += ["fps=12", f"scale={want.width or min(w, 640)}:-2:flags=lanczos", "split[x][y];[x]palettegen[p];[y][p]paletteuse"]
        else:
            steps.append(f"scale={want.width // 2 * 2}:-2" if want.width else "scale=trunc(iw/2)*2:trunc(ih/2)*2")
        graph.append(v + ",".join(steps) + "[vout]")
    if keep_sound:
        steps = [cut.rstrip(",")] if cut else []
        if want.speed and want.speed != 1:
            left, tempo = want.speed, []
            while left > 2 or left < 0.5:
                tempo.append(2.0 if left > 2 else 0.5)
                left /= tempo[-1]
            steps += [f"atempo={t:.4f}" for t in [*tempo, left]]
        if want.volume is not None:
            steps.append(f"volume={want.volume}")
        graph.append(a + (",".join(steps) or "anull") + "[aout]")
    args += ["-filter_complex", ";".join(graph)]
    args += ([] if only_sound else ["-map", "[vout]"]) + (["-map", "[aout]"] if keep_sound else [])
    crf = {"small": 30, "normal": 23, "high": 18}[want.size]
    rate = {"small": "96k", "normal": "160k", "high": "256k"}[want.size]
    if kind in (".mp4", ".mov"):
        args += ["-c:v", "libx264", "-crf", str(crf), "-preset", "veryfast", "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-c:a", "aac", "-b:a", rate]
    elif kind == ".webm":
        args += ["-c:v", "libvpx-vp9", "-crf", str(crf + 8), "-b:v", "0", "-deadline", "realtime", "-cpu-used", "5", "-c:a", "libopus", "-b:a", rate]
    elif kind in (".jpg", ".png"):
        args += ["-frames:v", "1", "-update", "1"]
    elif kind != ".gif" and kind != ".wav":
        args += ["-b:a", rate]
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="ai-office-", ignore_cleanup_errors=True) as folder:
        if subtitles:  # under a plain name, because a path would have to be escaped for the filter
            shutil.copyfile(subtitles, Path(folder) / "phude.srt")
        part = Path(folder) / f"ket-qua{kind}"
        code, out = _run([*args, "-map_metadata", "-1", str(part)], Path(folder))
        if code or not part.is_file() or not part.stat().st_size:
            why = next((line for line in reversed(out.splitlines()) if re.search(r"error|invalid|no such|unable|failed", line, re.I)), "")
            raise MediaError("FFmpeg không làm được việc này" + (f": {why.strip()[:200]}" if why else "."))
        shutil.move(part, target)
    done = info(target).text if kind in MEDIA else f"{target.name}: {target.stat().st_size / 1000:.0f} KB"
    return "Đã tạo " + done
