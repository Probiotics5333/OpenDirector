"""OpenDirector's framework-independent project capabilities."""
import os
import shutil
from pathlib import Path


def _ensure_media_tools() -> None:
    """Prefer the bundled FFmpeg when the host PATH does not provide one.

    Every media step shells out to ``ffmpeg``/``ffprobe`` by name, so a server
    started from a shell without them fails the workshop with a generic media
    error. The checkout ships a build under tools/ffmpeg/bin; use it silently.
    """
    if shutil.which('ffmpeg') and shutil.which('ffprobe'):
        return
    bundled = Path(__file__).resolve().parents[4] / 'tools' / 'ffmpeg' / 'bin'
    if not any((bundled / name).is_file() for name in ('ffmpeg.exe', 'ffmpeg')):
        return
    os.environ['PATH'] = os.pathsep.join([str(bundled), os.environ.get('PATH', '')])


_ensure_media_tools()
