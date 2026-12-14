"""Bounded FFmpeg/PySceneDetect processing; all work stays in a task directory."""
import json
import math
import os
from pathlib import Path
import re
import subprocess
import tempfile
from bisect import bisect_left
from contextlib import contextmanager
from io import BytesIO
from opendirector.domain.projects import ProjectError
from opendirector.media.processing import _frame_sync_option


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
    root = Path(os.environ.get('OPENDIRECTOR_TEMP_DIR') or tempfile.gettempdir())
    try:
        root.mkdir(parents=True, exist_ok=True)
        work = tempfile.TemporaryDirectory(prefix='od-character-', dir=root)
    except PermissionError:
        fallback = Path.cwd() / '.cache' / 'character-workshop'
        fallback.mkdir(parents=True, exist_ok=True)
        work = tempfile.TemporaryDirectory(prefix='od-character-', dir=fallback)
    with work as folder:
        yield Path(folder)


def ffmpeg(*args, capture=False):
    try:
        return subprocess.run(['ffmpeg', '-nostdin', '-hide_banner', '-loglevel', 'error', '-y', *map(str, args)],
                              check=True, stdout=subprocess.PIPE if capture else subprocess.DEVNULL,
                              stderr=subprocess.PIPE, timeout=600).stdout
    except (OSError, subprocess.SubprocessError):
        fail('workshop_media')


def shot_change_times(clip):
    """Return strong pixel-change candidates on the prepared clip's clock."""
    result = subprocess.run([
        'ffmpeg', '-nostdin', '-hide_banner', '-loglevel', 'info', '-i', str(clip), '-an',
        '-vf', r'select=gt(scene\,0.14),showinfo', '-f', 'null', '-',
    ], capture_output=True, check=True, timeout=30)
    return [float(time) for time in re.findall(rb'pts_time:(\d+(?:\.\d+)?)', result.stderr)]


def timestamped_frame_sheet(clip, info, start=0, end=None, *, detail=False):
    end = info['duration'] if end is None else end
    if any(type(time) not in (int, float) for time in (start, end)) or not 0 <= start < end <= info['duration'] + 0.001:
        raise ValueError('Choose a nonempty range inside the current clip.')
    times = info['times']
    first, last = bisect_left(times, start), bisect_left(times, end) - 1
    if first > last:
        raise ValueError('Choose a range that includes at least one video frame.')
    width, height, max_frames, max_columns = (480, 360, 12, 3) if detail else (320, 180, 16, 4)
    count = min(max_frames, last - first + 1)
    indices = [round(first + i * (last - first) / max(1, count - 1)) for i in range(count)]
    return render_frame_sheets(clip, times, indices, width, height, max_frames, max_columns)[0]


def timestamped_frame_sequence(clip, info, max_sheets):
    """Sample one continuous sequence across the clip, paginated for input size."""
    if max_sheets < 1:
        return []
    times = info['times']
    count = min(len(times), math.ceil(info['duration'] * 6), max_sheets * 16)
    indices = [round(i * (len(times) - 1) / max(1, count - 1)) for i in range(count)]
    return render_frame_sheets(clip, times, indices, 320, 180, 16, 4)


def timestamped_candidate_frames(clip, info, candidates, max_sheets):
    """Sample inside each original audio candidate and pack the results into sheets."""
    times = info['times']
    ranges = []
    for group, (start, end) in enumerate(candidates, 1):
        first, last = bisect_left(times, start), bisect_left(times, end) - 1
        if last - first + 1 >= 3:
            target = min(last - first + 1, max(5, math.ceil((end - start) * 6)))
            ranges.append((group, first, last, target))
    capacity = max_sheets * 16
    if len(ranges) * 3 > capacity:
        ranges = sorted(sorted(ranges, key=lambda row: row[2] - row[1], reverse=True)[:capacity // 3])
    if not ranges:
        return []

    counts = [3] * len(ranges)
    for _ in range(min(capacity, sum(row[3] for row in ranges)) - sum(counts)):
        index = min(range(len(ranges)), key=lambda i: counts[i] / ranges[i][3])
        counts[index] += 1

    indices, groups = [], []
    for (group, first, last, _), count in zip(ranges, counts):
        indices.extend(round(first + i * (last - first) / (count - 1)) for i in range(count))
        groups.extend([group] * count)
    sheets = render_frame_sheets(clip, times, indices, 320, 180, 16, 4)
    return [(jpeg, page, groups[i * 16:(i + 1) * 16]) for i, (jpeg, page) in enumerate(sheets)]


def subtitle_strips(clip, info, windows):
    """Two distinct frames per verified turn. Decode only the lower band in one pass."""
    from PIL import Image

    times = info['times']
    indices = []
    for start, end in windows:
        first, stop = bisect_left(times, start), bisect_left(times, end)
        if stop - first < 2:
            continue
        delta = (stop - first) // 4
        indices.append((first + delta, stop - 1 - delta))
    if len(indices) != len(windows) or not indices:
        return []
    chosen = sorted({i for pair in indices for i in pair})
    select = '+'.join(f'eq(n,{i})' for i in chosen)
    width = min(768, info['width'])
    height = max(2, min(240, round(width * info['height'] / info['width'] * .22)))
    pixels = ffmpeg('-i', clip, '-an', '-vf',
                    f"select='{select}',crop=iw:ih*0.22:0:ih-oh,scale={width}:{height}",
                    _frame_sync_option(), 'passthrough', '-frames:v', len(chosen), '-f', 'rawvideo',
                    '-pix_fmt', 'rgb24', 'pipe:1', capture=True)
    size = width * height * 3
    if len(pixels) != len(chosen) * size:
        return []
    frames = {i: pixels[j * size:(j + 1) * size] for j, i in enumerate(chosen)}
    return [Image.frombytes('RGB', (width, 2 * height), frames[i] + frames[j]) for i, j in indices]


def render_frame_sheets(clip, times, indices, width, height, page_size, max_columns):
    from PIL import Image, ImageDraw

    if not indices:
        return []
    selected = sorted(set(indices))
    select = '+'.join(f'eq(n,{i})' for i in selected)
    tile = f'scale={width}:{height}:force_original_aspect_ratio=decrease,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=0x171717'
    pixels = ffmpeg('-reinit_filter', 0, '-i', clip, '-an', '-vf', f"select='{select}',{tile}",
                    _frame_sync_option(), 'passthrough', '-frames:v', len(selected), '-f', 'rawvideo', '-pix_fmt', 'rgb24',
                    'pipe:1', capture=True)
    bytes_per_frame = width * height * 3
    if len(pixels) != bytes_per_frame * len(selected):
        fail('workshop_media')
    offsets = {index: pos * bytes_per_frame for pos, index in enumerate(selected)}
    sheets = []
    for first in range(0, len(indices), page_size):
        page = indices[first:first + page_size]
        columns = min(max_columns, len(page))
        rows = math.ceil(len(page) / columns)
        sheet = Image.new('RGB', (width * columns, (height + 20) * rows), '#171717')
        draw = ImageDraw.Draw(sheet)
        for i, index in enumerate(page):
            x, y = i % columns * width, i // columns * (height + 20)
            offset = offsets[index]
            image = Image.frombytes('RGB', (width, height), pixels[offset:offset + bytes_per_frame])
            sheet.paste(image, (x, y))
            draw.text((x + 8, y + height + 1), f'{times[index]:.3f}s', fill='white')
        with BytesIO() as buffer:
            sheet.save(buffer, 'JPEG', quality=86)
            sheets.append((buffer.getvalue(), tuple(times[i] for i in page)))
    return sheets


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
    while len(boundaries) > 2:
        short = next((i for i in range(len(boundaries) - 1) if boundaries[i + 1] - boundaries[i] < .5 - 1e-8), None)
        if short is None:
            break
        choices = ([short] if short else []) + ([short + 1] if short + 1 < len(boundaries) - 1 else [])
        boundary = min(choices, key=lambda i: ((scores or {}).get(boundaries[i], 0), i))
        boundaries.pop(boundary)
    shot_starts = set(boundaries) | set(cuts)
    if maximum:
        expanded = [0.]
        for end in boundaries[1:]:
            start = expanded[-1]
            count = math.ceil((end - start) / maximum - 1e-9)
            if (end - start) / count < .5 - 1e-8:
                fail('workshop_duration')
            expanded.extend(start + (end - start) * i / count for i in range(1, count))
            expanded.append(end)
        boundaries = expanded
    return [dict(start=a, end=b, internalCuts=[c for c in cuts if a < c < b],
                 continuesShot=a not in shot_starts)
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
    ffmpeg('-reinit_filter', 0, '-i', path, '-vf', f"select='eq(n,{index})'", '-frames:v', 1, output)
    return info['times'][index]


def tempo_filters(speed):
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
        _frame_sync_option(), 'vfr', '-c:v', 'libx264', '-preset', 'fast', '-pix_fmt', 'yuv420p', output)
    return first


def prepare(source, start, end, seconds, fps, output, *, info=None):
    duration = end - start
    if duration <= 0:
        fail('workshop_media')
    if info is None:
        info = facts(source)
    indices = interval_frames(info, start, end)
    speed = duration / seconds
    audio_args = reference_audio(source, info, info['times'][indices[0]], end,
                                 speed=speed, output_seconds=seconds)
    ffmpeg('-copyts', '-reinit_filter', 0, '-i', source, '-map', '0:v:0', *audio_args, '-vf',
        f'trim=start_frame={indices[0]}:end_frame={indices[-1]+1},setpts=(PTS-STARTPTS)*{seconds / duration:.12f},tpad=stop_mode=clone:stop_duration={seconds},fps={fps},scale=trunc(iw/2)*2:trunc(ih/2)*2',
        '-t', seconds, '-max_muxing_queue_size', 1024, '-c:v', 'libx264', '-preset', 'fast', '-pix_fmt', 'yuv420p', output)


def restore(raw, duration, fps, output):
    scale = duration / facts(raw)['duration']
    timing = (f'setpts=(PTS-STARTPTS)*{scale:.12f},fps={fps},'
              f'tpad=stop_mode=clone:stop_duration={duration:.12f}')
    ffmpeg('-i', raw, '-an', '-vf',
        f'{timing},scale=trunc(iw/2)*2:trunc(ih/2)*2',
        '-t', duration, '-c:v', 'libx264', '-preset', 'fast', '-pix_fmt', 'yuv420p', output)
    if abs(facts(output)['duration'] - duration) > 1 / fps + .002:
        fail('workshop_duration')


def compose(source, segments, fps, width, height, output, folder):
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
