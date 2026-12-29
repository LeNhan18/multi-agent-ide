"""Video and sound tools, with the FFmpeg the app ships."""
import subprocess

import pytest

pytest.importorskip("imageio_ffmpeg")
from backend.app.tools import media  # noqa: E402
from backend.app.tools.connectors import TOOLS, Place, ToolError, call, needs  # noqa: E402


@pytest.fixture(scope="module")
def clips(tmp_path_factory):
    folder = tmp_path_factory.mktemp("phim ảnh")
    run = [media.ffmpeg(), "-y", "-loglevel", "error"]
    subprocess.run([*run, "-f", "lavfi", "-i", "testsrc=s=640x360:d=4:r=25", "-f", "lavfi", "-i", "sine=d=4", "-pix_fmt", "yuv420p", str(folder / "dài.mp4")], check=True)
    subprocess.run([*run, "-f", "lavfi", "-i", "color=red:s=360x640:d=2:r=30", "-pix_fmt", "yuv420p", str(folder / "câm.mp4")], check=True)
    (folder / "chữ.srt").write_text("1\n00:00:00,000 --> 00:00:02,000\nXin chào\n", encoding="utf-8")
    return folder


def test_cut_crop_and_formats(clips, tmp_path):
    facts = media.info(clips / "dài.mp4")
    assert (facts.width, facts.height, facts.sound) == (640, 360, True) and facts.seconds == pytest.approx(4, abs=0.1)
    media.make([clips / "dài.mp4"], tmp_path / "a.mp4", {"start": "0:01", "end": 3, "crop": "9:16", "speed": 2}, clips / "chữ.srt")
    cut = media.info(tmp_path / "a.mp4")
    assert cut.seconds == pytest.approx(1, abs=0.15) and cut.height == 360 and cut.width == 202 and cut.sound
    for name in ("a.gif", "a.mp3", "a.webm", "a.png", "a.wav"):
        assert media.make([clips / "dài.mp4"], tmp_path / name, {"end": 1}).startswith("Đã tạo") and (tmp_path / name).stat().st_size


def test_join_clips_of_different_shapes(clips, tmp_path):
    media.make([clips / "dài.mp4", clips / "câm.mp4"], tmp_path / "nối.mp4", {"start": 1})
    joined = media.info(tmp_path / "nối.mp4")
    assert joined.seconds == pytest.approx(5, abs=0.2) and (joined.width, joined.height) == (640, 360) and joined.sound


def test_problems_are_said_plainly(clips, tmp_path):
    (tmp_path / "giả.mp4").write_text("#EXTM3U\n#EXTINF:1,\n/etc/passwd\n")
    with pytest.raises(media.MediaError, match="không phải video"):
        media.info(tmp_path / "giả.mp4")
    for args, why in (({"start": 9}, "nằm ngoài"), ({"start": "abc"}, "chưa đúng"), ({"filter": "x"}, "chưa đúng"), ({"crop": "2:1"}, "Khung hình")):
        with pytest.raises(media.MediaError, match=why):
            media.make([clips / "dài.mp4"], tmp_path / "x.mp4", args)
    with pytest.raises(media.MediaError, match="không có tiếng"):
        media.make([clips / "câm.mp4"], tmp_path / "x.mp3")
    assert media.seconds("1:02:03.5") == 3723.5 and media.seconds("1:15") == 75 and media.seconds(7) == 7


async def test_tool_keeps_the_original(clips, tmp_path):
    saved = {}
    place = Place(more=clips, save=lambda name, data: saved.setdefault(name, data) and name)
    said = await call("media_make", {"inputs": [str(clips / "dài.mp4")], "to": "ngắn.mp4", "options": {"end": 1}}, place)
    assert "ngắn.mp4" in said and saved["ngắn.mp4"][4:8] == b"ftyp" and place.made == ["ngắn.mp4"]
    with pytest.raises(ToolError, match="đặt tên khác"):
        await call("media_make", {"inputs": ["dài.mp4"], "to": "dài.mp4"}, Place(root=clips, write=True))
    assert ".mp4" in needs("media_make") and TOOLS["media_info"].effect == "read"
