"""Unit tests for video and animation exporters."""

import os
import subprocess
import pytest
from PIL import Image
from math_video_engine.encoders.gif import encode_gif
from math_video_engine.encoders.webp import encode_webp
from math_video_engine.encoders.mp4 import encode_mp4, is_ffmpeg_available
from math_video_engine.encoders.frame_sequence import export_frame_sequence


def create_dummy_frames(count=5, size=(100, 100)):
    return [Image.new("RGBA", size, (i * 40, 50, 100, 255)) for i in range(count)]


def test_encode_gif(tmp_path):
    frames = create_dummy_frames()
    out_file = str(tmp_path / "test.gif")
    result = encode_gif(frames, out_file, fps=10)
    assert os.path.exists(result)
    assert os.path.getsize(result) > 0


def test_encode_webp(tmp_path):
    frames = create_dummy_frames()
    out_file = str(tmp_path / "test.webp")
    result = encode_webp(frames, out_file, fps=10)
    assert os.path.exists(result)
    assert os.path.getsize(result) > 0


def test_export_frame_sequence(tmp_path):
    frames = create_dummy_frames(count=3)
    out_dir = str(tmp_path / "frames")
    result = export_frame_sequence(frames, out_dir, prefix="img")
    assert os.path.exists(result)
    files = sorted(os.listdir(result))
    assert len(files) == 3
    assert files[0] == "img_00001.png"


def test_encode_mp4(tmp_path):
    if not is_ffmpeg_available():
        pytest.skip("FFmpeg not installed")
    frames = create_dummy_frames(count=10, size=(128, 128))
    out_file = str(tmp_path / "test.mp4")
    result = encode_mp4(frames, out_file, fps=10)
    assert os.path.exists(result)
    assert os.path.getsize(result) > 0


def test_empty_frames_error(tmp_path):
    with pytest.raises(ValueError):
        encode_gif([], str(tmp_path / "empty.gif"))
    with pytest.raises(ValueError):
        encode_webp([], str(tmp_path / "empty.webp"))
    if is_ffmpeg_available():
        with pytest.raises(ValueError):
            encode_mp4([], str(tmp_path / "empty.mp4"))


@pytest.mark.parametrize("fps,count", [(30, 90), (25, 50), (24, 48), (60, 120)])
def test_gif_lasts_as_long_as_the_video(tmp_path, fps, count):
    frames = [Image.new("RGBA", (8, 8), (i % 256, 0, 0, 255)) for i in range(count)]
    path = encode_gif(iter(frames), str(tmp_path / "test.gif"), fps=fps)
    durations = []
    with Image.open(path) as gif:
        for index in range(gif.n_frames):
            gif.seek(index)
            durations.append(gif.info["duration"])
    assert sum(durations) == pytest.approx(1000 * count / fps, abs=10)
    assert min(durations) >= 20, "viewers play frames below 20 ms much slower"


def test_webp_lasts_as_long_as_the_video(tmp_path):
    frames = [Image.new("RGBA", (16, 16), (i * 2, 0, 0, 255)) for i in range(90)]
    path = encode_webp(frames, str(tmp_path / "test.webp"), fps=60)
    with Image.open(path) as webp:
        total = 0
        for index in range(webp.n_frames):
            webp.seek(index)
            webp.load()
            total += webp.info["duration"]
    assert total == pytest.approx(1500, abs=2)


def test_mp4_reports_why_ffmpeg_failed(tmp_path):
    if not is_ffmpeg_available():
        pytest.skip("FFmpeg not installed")
    odd = create_dummy_frames(count=3, size=(101, 101))  # H.264 in yuv420p needs even sides
    with pytest.raises(RuntimeError, match="divisible by 2"):
        encode_mp4(odd, str(tmp_path / "odd.mp4"), fps=10)


def test_mp4_accepts_frames_without_alpha(tmp_path):
    if not is_ffmpeg_available():
        pytest.skip("FFmpeg not installed")
    frames = [Image.new("RGB", (64, 64), (200, 30, 30)) for _ in range(5)]
    path = encode_mp4(frames, str(tmp_path / "rgb.mp4"), fps=5)
    out = export_frame_sequence([], str(tmp_path / "out"))
    subprocess.run(["ffmpeg", "-loglevel", "error", "-i", path, "-frames:v", "1", f"{out}/f.png"], check=True)
    with Image.open(f"{out}/f.png") as first:
        assert all(abs(a - b) < 12 for a, b in zip(first.convert("RGB").getpixel((32, 32)), (200, 30, 30)))
