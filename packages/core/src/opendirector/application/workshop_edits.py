"""Pure source-time edits. Historical inference snapshots are never rewritten."""
from uuid import uuid5
import math
from opendirector.domain.creation.character_workshop import matches_video_candidate
from opendirector.domain.projects import ProjectError


def invalid(code='workshop_edit_range'):
    raise ProjectError('结果轨已有片段，请确认替换。' if code=='workshop_replace_confirmation' else '请在片段内部切分，或选择相邻片段合并。', 409, code=code)


def result_clips(segment):
    if segment.intent == 'keep':
        return [dict(start=segment.start,end=segment.end,runId=None)]
    if segment.adoptedRunId:
        return [dict(start=segment.start,end=segment.end,runId=str(segment.adoptedRunId))]
    return [c.model_dump(mode='json') for c in segment.resultClips or ()]


def current_candidate(data, segment):
    if segment.intent == 'keep' or segment.adoptedRunId or segment.resultClips is not None:
        return None
    return next((run for run in reversed(data.runs)
                 if (not segment.selectedRunId or run.id == segment.selectedRunId)
                 and matches_video_candidate(run, segment, data.source)), None)


def placed_clips(data, segment):
    candidate = current_candidate(data, segment)
    if candidate:
        return [dict(start=segment.start, end=segment.end, runId=str(candidate.id))]
    return result_clips(segment)


def export_clips(data, segment):
    clips = []
    cursor = segment.start
    for clip in placed_clips(data, segment):
        if clip['start'] - cursor > 1e-7:
            clips.append(dict(start=cursor, end=clip['start'], runId=None))
        clips.append(clip)
        cursor = clip['end']
    if segment.end - cursor > 1e-7:
        clips.append(dict(start=cursor, end=segment.end, runId=None))
    return clips


def normalized(value, clips):
    merged=[]
    for clip in clips:
        if merged and merged[-1]['runId']==clip['runId'] and abs(merged[-1]['end']-clip['start'])<1e-7:
            merged[-1]['end']=clip['end']
        else:
            merged.append(dict(clip))
    source_only=bool(merged) and all(c['runId'] is None for c in merged) and abs(merged[0]['start']-value['start'])<1e-7 and abs(merged[-1]['end']-value['end'])<1e-7 and all(abs(a['end']-b['start'])<1e-7 for a,b in zip(merged,merged[1:]))
    value.update(intent='keep' if source_only else 'replace', adoptedRunId=None, selectedRunId=None, promptOverride='', promptLocked=False, resultClips=None if source_only else merged)
    return value


def edit(data, name, request, identity):
    value=data.model_dump(mode='json')
    by_id={str(s.id):s for s in data.segments}
    ids=request.get('segmentIds') or ([request['segmentId']] if request.get('segmentId') else [])
    ids=[str(i) for i in ids]
    if not ids or len(set(ids))!=len(ids) or any(i not in by_id for i in ids):
        invalid()
    selected=[s for s in data.segments if str(s.id) in ids]
    if name=='split':
        segment=selected[0]
        frame=math.floor(request['time']*data.fps+.5)
        if not math.floor(segment.start*data.fps+.5) < frame < math.floor(segment.end*data.fps+.5):
            invalid()
        time=round(frame/data.fps, 6)
        pieces=[]
        for start,end,sid in ((segment.start,time,str(segment.id)),(time,segment.end,str(uuid5(identity,'right')))):
            part=segment.model_dump(mode='json')
            part.update(id=sid,start=start,end=end,internalCuts=[c for c in segment.internalCuts if start<c<end])
            if start != segment.start:
                part['continuesShot'] = False
            part.pop('arkReferences', None)
            part['bindings']=[]
            for binding in segment.bindings:
                anchors = [dict(a.model_dump(mode='json'), time=a.time if start <= a.time < end else a.decodedTime)
                           for a in binding.anchors if start <= a.decodedTime < end]
                if anchors:
                    part['bindings'].append({**binding.model_dump(mode='json'),'anchors':anchors})
            clips=[{**c,'start':max(start,c['start']),'end':min(end,c['end'])} for c in placed_clips(data, segment) if c['start']<end-1e-7 and c['end']>start+1e-7]
            pieces.append(normalized(part,clips))
        index=next(i for i,s in enumerate(data.segments) if s.id==segment.id)
        value['segments'][index:index+1]=pieces
    elif name=='merge':
        indices=[i for i,s in enumerate(data.segments) if str(s.id) in ids]
        if len(indices)<2 or indices!=list(range(indices[0],indices[-1]+1)):
            invalid()
        merged=selected[0].model_dump(mode='json')
        merged.pop('arkReferences', None)
        if any(s.rules != selected[0].rules for s in selected):
            merged.pop('rules', None)
        merged['end']=selected[-1].end
        merged['internalCuts']=sorted({c for s in selected for c in s.internalCuts}
                                     | {s.start for s in selected[1:] if not s.continuesShot})
        bindings={}
        for s in selected:
            for b in s.bindings:
                retained=bindings.setdefault(str(b.id),b.model_dump(mode='json'))
                retained['anchors']=sorted({a['id']:a for a in [*retained['anchors'],*[a.model_dump(mode='json') for a in b.anchors]]}.values(),key=lambda a:a['time'])
        if len(bindings)>26:
            invalid()
        merged['bindings']=[{**b,'label':chr(65+i)} for i,b in enumerate(bindings.values())]
        clips=[c for s in selected for c in placed_clips(data, s)]
        value['segments'][indices[0]:indices[-1]+1]=[normalized(merged,clips)]
    elif name in {'keep','deleteResult'}:
        if name=='keep' and not request.get('replaceConfirmed') and any(placed_clips(data, s) for s in selected):
            invalid('workshop_replace_confirmation')
        for segment in value['segments']:
            if segment['id'] in ids:
                segment.update(intent='keep' if name=='keep' else 'replace',adoptedRunId=None,selectedRunId=None,resultClips=None if name=='keep' else [])
    else:
        invalid()
    value['export']=None
    return value
