"""Bounded FFmpeg/PySceneDetect processing; all work stays in a task directory."""
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from contextlib import contextmanager
from opendirector.domain.projects import ProjectError


def fail(code):
    messages = {
        'workshop_short': '视频有效画面不足 0.5 秒，请更换素材。',
        'workshop_media': '无法处理视频，请检查 FFmpeg 和有效视频流。',
        'workshop_scenedetect': '自动分镜需要安装 scenedetect[opencv]。',
        'workshop_duration': '生成视频的实际时长与请求不符，原始结果已保留，请检查后恢复。',
    }
    raise ProjectError(messages[code], 409, code=code)


@contextmanager
def workspace():
    root = Path(os.environ.get('OPENDIRECTOR_TEMP_DIR') or ('D:/CodexCache/Temp' if os.name == 'nt' and Path('D:/').exists() else tempfile.gettempdir()))
    root.mkdir(parents=True, exist_ok=True)
    try:
        work = tempfile.TemporaryDirectory(prefix='od-character-', dir=root)
    except PermissionError:
        # Some managed Windows installations allow the shell but deny Python
        # writes to D:\CodexCache. Stay off the system drive in that case.
        fallback = Path.cwd() / '.cache' / 'character-workshop'
        fallback.mkdir(parents=True, exist_ok=True)
        work = tempfile.TemporaryDirectory(prefix='od-character-', dir=fallback)
    with work as folder:
        yield Path(folder)


def ffmpeg(*args):
    try:
        subprocess.run(['ffmpeg', '-nostdin', '-hide_banner', '-loglevel', 'error', '-y', *map(str, args)],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=600)
    except (OSError, subprocess.SubprocessError):
        fail('workshop_media')


def facts(path):
    try:
        value = json.loads(subprocess.check_output(['ffprobe', '-v', 'error', '-select_streams', 'v:0',
            '-show_streams', '-show_frames', '-show_entries',
            'stream=width,height,avg_frame_rate,start_time,duration:frame=best_effort_timestamp_time,pkt_duration_time,duration_time',
            '-of', 'json', str(path)], timeout=120))
        stream = value['streams'][0]
        frames = value['frames']
        times = [float(f['best_effort_timestamp_time']) for f in frames]
        step = (times[-1] - times[-2]) if len(times) > 1 else 0
        last = frames[-1]
        end = times[-1] + float(last.get('duration_time') or last.get('pkt_duration_time') or step)
        # Reordered VFR packets may attach a DTS gap to the final displayed
        # frame. Honor a valid video-track presentation end inside that range,
        # never the container duration (which can include a longer audio track).
        if stream.get('duration'):
            stream_end = float(stream.get('start_time') or times[0]) + float(stream['duration'])
            if times[-1] < stream_end <= end + max(step, 1e-6):
                end = stream_end
        duration = end - times[0]
        num, den = map(float, stream['avg_frame_rate'].split('/'))
        if not math.isfinite(duration) or duration <= 0:
            raise ValueError()
        return dict(duration=duration, fps=num / den if den and num else 25,
                    width=stream['width'], height=stream['height'], video_start=times[0],
                    times=[t - times[0] for t in times])
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, IndexError):
        fail('workshop_media')


def require_duration(duration):
    if duration < .5 - 1e-8:
        fail('workshop_short')


def merge_cuts(duration, cuts, maximum=None, scores=None):
    require_duration(duration)
    cuts = sorted({float(c) for c in cuts if 0 < c < duration})
    boundaries = [0., *cuts, duration]
    # Deterministic tie rule: merge short intervals into the previous one.
    while len(boundaries) > 2:
        short = next((i for i in range(len(boundaries) - 1) if boundaries[i + 1] - boundaries[i] < .5 - 1e-8), None)
        if short is None:
            break
        choices = ([short] if short else []) + ([short + 1] if short + 1 < len(boundaries) - 1 else [])
        boundary = min(choices, key=lambda i: ((scores or {}).get(boundaries[i], 0), i))
        boundaries.pop(boundary)
    if maximum:
        expanded = [0.]
        for end in boundaries[1:]:
            start = expanded[-1]
            count = math.ceil((end - start) / maximum - 1e-9)
            if (end - start) / count < .5 - 1e-8:
                fail('workshop_duration')
            expanded.extend(start + (end - start) * i / count for i in range(1, count + 1))
        boundaries = expanded
    return [dict(start=a, end=b, internalCuts=[c for c in cuts if a < c < b])
            for a, b in zip(boundaries, boundaries[1:])]


def detect(path, threshold=3., maximum=None):
    info = facts(path)
    require_duration(info['duration'])
    try:
        from scenedetect import open_video, SceneManager, AdaptiveDetector, StatsManager
    except ImportError:
        fail('workshop_scenedetect')
    video = open_video(str(path))
    stats = StatsManager()
    manager = SceneManager(stats_manager=stats)
    manager.add_detector(AdaptiveDetector(adaptive_threshold=threshold, min_scene_len=1))
    manager.detect_scenes(video, show_progress=False)
    points = [scene[0] for scene in manager.get_scene_list(start_in_scene=True)][1:]
    # Detector indices identify frames; actual PTS, not average FPS, supplies VFR cut times.
    if any(p.get_frames() >= len(info['times']) for p in points):
        fail('workshop_media')
    cuts = [info['times'][point.get_frames()] for point in points]
    scores = {cut: (stats.get_metrics(p.get_frames(), ['content_val'])[0] or 0) for p, cut in zip(points, cuts)}
    cuts = filter_flashes(path, cuts, info['fps'])
    return info, merge_cuts(info['duration'], cuts, maximum, scores)


def filter_flashes(path, cuts, fps):
    """Conservative brightness-flash heuristic; never claims general flash detection."""
    import cv2
    import numpy as np
    capture = cv2.VideoCapture(str(path))
    removed = set()
    def sample(time):
        capture.set(cv2.CAP_PROP_POS_MSEC, max(0, time) * 1000)
        ok, frame = capture.read()
        if not ok:
            return None
        return cv2.cvtColor(cv2.resize(frame, (64, 36)), cv2.COLOR_BGR2GRAY).astype(float)
    try:
        for a, b in zip(cuts, cuts[1:]):
            if b - a > .12:
                continue
            before, middle, after = sample(a - 1 / fps), sample((a + b) / 2), sample(b + 1 / fps)
            if any(frame is None for frame in (before, middle, after)):
                continue
            outer = np.mean(np.abs((before-before.mean())-(after-after.mean())))
            if outer < 8 and abs(before.mean()-after.mean()) < 12 and abs(middle.mean()-(before.mean()+after.mean())/2) > 35:
                removed.update((a, b))
    finally:
        capture.release()
    return [c for c in cuts if c not in removed]


def interval_frames(info, start=0, end=None):
    indices = [i for i, time in enumerate(info['times']) if start <= time and (end is None or time < end)]
    if not indices:
        fail('workshop_media')
    return indices


def frame(path, time, output, *, start=0, end=None, info=None):
    if info is None:
        info = facts(path)
    index = min(interval_frames(info, start, end), key=lambda i: abs(info['times'][i] - time))
    # Decode the selected presentation index, without rounded gte(t, ...) or
    # filter resets when concatenated clips change color metadata.
    ffmpeg('-reinit_filter', 0, '-i', path, '-vf', f"select='eq(n,{index})'", '-frames:v', 1, output)
    return info['times'][index]


def tempo_filters(speed):
    # Chain supported ratios so even the shortest slow-down stays pitch-preserving.
    factors = []
    while speed < .5:
        factors.append(.5)
        speed *= 2
    while speed > 2:
        factors.append(2)
        speed /= 2
    if not math.isclose(speed, 1, abs_tol=1e-8):
        factors.append(speed)
    return [f'atempo={ratio:.12f}' for ratio in factors]


def reference_audio(source, info, start, end, *, speed=1, output_seconds=None):
    try:
        audio = subprocess.check_output(['ffprobe', '-v', 'error', '-select_streams', 'a:0',
            '-show_entries', 'stream=index', '-of', 'csv=p=0', str(source)], timeout=30).strip()
    except (OSError, subprocess.SubprocessError):
        fail('workshop_media')
    if not audio:
        return ['-an']
    # -copyts keeps the common input clock. Rebase both tracks at the first
    # selected video frame, retaining leading silence for delayed audio.
    origin = info.get('video_start', 0)
    absolute = origin + start
    filters = [f'atrim=start={absolute:.12f}:end={origin+end:.12f}',
               f'asetpts=PTS-({absolute:.12f})/TB', 'aresample=48000:async=1:first_pts=0',
               *tempo_filters(speed)]
    if output_seconds is not None:
        filters.extend((f'apad=whole_dur={output_seconds:.12f}', f'atrim=duration={output_seconds:.12f}'))
    return ['-map', '0:a:0', '-af', ','.join(filters), '-c:a', 'aac', '-b:a', '128k']


def extract_segment(source, start, end, output, *, info=None, include_audio=False):
    if info is None:
        info = facts(source)
    indices = interval_frames(info, start, end)
    first = info['times'][indices[0]]
    vf = f'trim=start_frame={indices[0]}:end_frame={indices[-1]+1},setpts=PTS-STARTPTS'
    audio_args = reference_audio(source, info, first, end) if include_audio else ['-an']
    ffmpeg('-copyts', '-reinit_filter', 0, '-i', source, '-map', '0:v:0', *audio_args, '-vf', vf,
        '-fps_mode', 'vfr', '-c:v', 'libx264', '-preset', 'fast', '-pix_fmt', 'yuv420p', output)
    return first


def prepare(source, start, end, seconds, fps, output, *, info=None):
    duration = end - start
    require_duration(duration)
    if info is None:
        info = facts(source)
    indices = interval_frames(info, start, end)
    speed = duration / seconds
    audio_args = reference_audio(source, info, info['times'][indices[0]], end,
                                 speed=speed, output_seconds=seconds)
    ffmpeg('-copyts', '-reinit_filter', 0, '-i', source, '-map', '0:v:0', *audio_args, '-vf',
        f'trim=start_frame={indices[0]}:end_frame={indices[-1]+1},setpts=(PTS-STARTPTS)*{seconds / duration:.12f},fps={fps},scale=trunc(iw/2)*2:trunc(ih/2)*2',
        '-t', seconds, '-c:v', 'libx264', '-preset', 'fast', '-pix_fmt', 'yuv420p', output)


def restore(raw, duration, requested, fps, output):
    info = facts(raw)
    delta = info['duration'] - requested
    tolerance = max(2 / info['fps'], .08)
    # Some generated clips include up to four extra frames. Cut that tail on
    # the reference timeline so it cannot shift actions relative to the audio.
    overrun = max(tolerance, min(4 / info['fps'], .2))
    if not -tolerance - 1e-6 <= delta <= overrun + 1e-6:
        fail('workshop_duration')
    timing = 'setpts=PTS-STARTPTS,'
    if delta > 1e-6:
        timing += f'trim=duration={requested:.12f},'
    scale = duration / min(info['duration'], requested)
    ffmpeg('-i', raw, '-an', '-vf',
        f'{timing}setpts=PTS*{scale:.12f},fps={fps},scale=trunc(iw/2)*2:trunc(ih/2)*2',
        '-t', duration, '-c:v', 'libx264', '-preset', 'fast', '-pix_fmt', 'yuv420p', output)
    if abs(facts(output)['duration'] - duration) > 1 / fps + .002:
        fail('workshop_duration')


def compose(source, segments, fps, width, height, output, folder):
    # Place every segment on the original global frame grid to avoid drift.
    offset = round(segments[0][0]*fps)
    entries = []
    for index, (start, end, path, keep) in enumerate(segments):
        stop = round(end * fps)
        count = stop - offset
        part = folder / f'part-{index}.mp4'
        vf = (f'setpts=PTS-STARTPTS,trim=start={start:.10f}:end={end:.10f},' if keep else '')
        vf += f'setpts=PTS-STARTPTS,fps={fps},scale={width // 2 * 2}:{height // 2 * 2},setsar=1,tpad=stop_mode=clone:stop_duration=1'
        ffmpeg('-i', path, '-an', '-vf', vf, '-frames:v', count, '-c:v', 'libx264', '-preset', 'fast', '-pix_fmt', 'yuv420p', part)
        entries.append(f"file '{part.as_posix()}'")
        offset = stop
    listing = folder / 'parts.txt'
    listing.write_text('\n'.join(entries), encoding='utf-8')
    duration=(round(segments[-1][1]*fps)-round(segments[0][0]*fps))/fps
    ffmpeg('-f', 'concat', '-safe', 0, '-i', listing, '-ss',round(segments[0][0]*fps)/fps,'-i', source, '-map', '0:v:0', '-map', '1:a:0?',
           '-c:v', 'copy', '-c:a', 'aac', '-t', duration, '-movflags', '+faststart', output)


def export_segment(source, clip, start, end, fps, width, height, output):
    count = round(end*fps)-round(start*fps)
    duration = count/fps
    ffmpeg('-i',clip,'-ss',round(start*fps)/fps,'-i',source,
        '-map','0:v:0','-map','1:a:0?',
        '-vf',f'setpts=PTS-STARTPTS,fps={fps},scale={width//2*2}:{height//2*2},setsar=1,tpad=stop_mode=clone:stop_duration=1',
        '-t',duration,'-frames:v',count,'-c:v','libx264','-preset','fast','-pix_fmt','yuv420p',
        '-c:a','aac','-movflags','+faststart',output)
