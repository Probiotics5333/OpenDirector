"""Real media and durable project contracts; generation/analysis are explicit doubles."""
import asyncio
import json
from pathlib import Path
from uuid import uuid4, UUID
from unittest.mock import AsyncMock

import pytest
from opendirector.media import character_workshop as media
from opendirector.application.character_workshop import CharacterWorkshop
from opendirector.application.creation_generation import CreationGeneration
from opendirector.application.creation_canvas import asset_ref
from opendirector.infrastructure.model_configs import ModelConfigs
from opendirector.domain.projects import ProjectError
from test_creation_canvas_service import project, send, ver


def writer_fixture(request):
    text = request.messages[0]['content'][0]['text']
    marker = '\nWorkshop prompt writer: '
    if marker not in text:
        return None
    task, _, payload = text.split(marker, 1)[1].partition('\nVerified input:\n')
    return task, json.loads(payload)


def writer_response(request):
    call = writer_fixture(request)
    if call is None:
        return None
    task, payload = call
    return json.dumps(dict(directions=[dict(id=entry['id'], direction=(
        '原位替换选框内实际可见的部分。' if 'Simplified Chinese' in request.messages[0]['content'][0]['text'] else
        f'{task} writing fixture {index + 1}: Edit only the visible subject in place.'))
        for index, entry in enumerate(payload['entries'])]))


@pytest.fixture
def anyio_backend():
    return 'asyncio'


@pytest.mark.parametrize(('duration','cuts','expected'), [
    (3.3,[2,2.3],[(0,2.3),(2.3,3.3)]),
    (2,[.3,1.7],[(0,2)]),
    (.5,[],[(0,.5)]),
    (1.4,[.3,.6,.9,1.2],[(0,1.4)]),
])
def test_short_intervals_cover_every_frame(duration,cuts,expected):
    segments=media.merge_cuts(duration,cuts)
    assert [(s['start'],s['end']) for s in segments]==expected
    assert all(s['end']-s['start']>=.5 for s in segments)
    assert sorted(c for s in segments for c in s['internalCuts'])==[c for c in cuts if c not in {s['start'] for s in segments}]


def test_short_input_and_maximum_never_drop_tail():
    with pytest.raises(ProjectError,match='0.5'):
        media.merge_cuts(.49,[])
    segments=media.merge_cuts(15.3,[],15)
    assert segments[0]['start']==0 and segments[-1]['end']==15.3
    assert all(.5<=s['end']-s['start']<=15 for s in segments)


def test_track_split_quantizes_to_the_same_frame_grid_as_the_canvas():
    from opendirector.application.workshop_edits import edit
    from opendirector.domain.creation.character_workshop import CharacterWorkshopData
    sid=uuid4()
    data=CharacterWorkshopData(duration=1.2,fps=25,segments=[dict(id=sid,start=0,end=1.2)])
    edited=CharacterWorkshopData.model_validate(edit(data,'split',dict(segmentId=str(sid),time=.5),uuid4()))
    assert [(s.start,s.end) for s in edited.segments]==[(0,.52),(.52,1.2)]
    assert all(s.resultClips==() for s in edited.segments)


def test_weak_boundary_is_removed_deterministically():
    assert media.merge_cuts(3.3,[2,2.3],scores={2:1,2.3:100})[0]['end']==2.3
    # A weaker right boundary joins the short interval to the following shot.
    assert [(s['start'],s['end']) for s in media.merge_cuts(3.3,[2,2.3],scores={2:100,2.3:1})]==[(0,2),(2,3.3)]


def fixture_media(path,seconds=.8):
    media.ffmpeg('-f','lavfi','-i','testsrc2=size=160x96:rate=25','-f','lavfi','-i','sine=frequency=440:sample_rate=48000',
        '-t',seconds,'-c:v','libx264','-pix_fmt','yuv420p','-c:a','aac',path)


def scene_colors(path, *, audio=False):
    media.ffmpeg('-f','lavfi','-i','color=c=red:s=160x96:r=30:d=0.5',
        '-f','lavfi','-i','color=c=blue:s=160x96:r=30:d=0.5',
        '-f','lavfi','-i','color=c=green:s=160x96:r=30:d=0.5',
        *(['-f','lavfi','-i','sine=frequency=440:sample_rate=48000:duration=1.5'] if audio else []),
        '-filter_complex','[0:v][1:v][2:v]concat=n=3:v=1:a=0[v]', '-map','[v]',
        *(['-map','3:a','-c:a','aac'] if audio else []), '-c:v','libx264','-pix_fmt','yuv420p',path)


def center_color(path):
    from PIL import Image
    with Image.open(path) as image:
        rgb=image.convert('RGB').getpixel((image.width//2,image.height//2))
    return max(range(3),key=lambda channel:rgb[channel])


def test_frame_sampling_and_reference_exclude_the_next_shot(tmp_path):
    source=tmp_path/'shots.mp4';scene_colors(source)
    sample=tmp_path/'sample.png'
    # The rounded timestamp 0.466667 is greater than 14/30: gte(t,...)
    # used to return frame 15 from the blue shot while reporting frame 14.
    decoded=media.frame(source,.5-1/30,sample)
    assert decoded==pytest.approx(.466667)
    assert center_color(sample)==0
    media.frame(source,.499999,sample,start=0,end=.5)
    assert center_color(sample)==0
    clip=tmp_path/'segment.mp4'
    assert media.extract_segment(source,.5,1,clip)==.5
    media.frame(clip,10,sample)
    assert center_color(sample)==2
    prepared=tmp_path/'prepared.mp4'
    media.prepare(source,.5,1,4,24,prepared)
    for time in (0,2,3.99):
        media.frame(prepared,time,sample)
        assert center_color(sample)==2
    with pytest.raises(ProjectError):
        media.frame(source,2,sample,start=2,end=3)


def test_frame_indices_survive_color_metadata_changes(tmp_path):
    # Stream-copy concatenation can change color metadata while geometry stays
    # constant. FFmpeg's default filter reinitialization resets select/trim n.
    parts=[]
    for i,color in enumerate(('red','blue')):
        part=tmp_path/f'color-{i}.mp4'
        metadata=('-color_range','tv','-colorspace','bt709','-color_primaries','bt709','-color_trc','bt709') if i else ()
        media.ffmpeg('-f','lavfi','-i',f'color={color}:size=64x64:rate=30:duration=0.5',
            '-c:v','libx264','-pix_fmt','yuv420p',*metadata,part)
        parts.append(part)
    listing=tmp_path/'parts.txt'
    listing.write_text('\n'.join(f"file '{p.as_posix()}'" for p in parts),encoding='utf8')
    source=tmp_path/'mixed-metadata.mp4'
    media.ffmpeg('-f','concat','-safe',0,'-i',listing,'-c','copy',source)
    sample=tmp_path/'sample.png'
    for time,color in ((.5-1/30,0),(.5,2)):
        assert media.frame(source,time,sample)==pytest.approx(time,abs=1e-6)
        assert center_color(sample)==color
    isolated=tmp_path/'isolated.mp4'
    media.extract_segment(source,0,.5,isolated)
    assert media.facts(isolated)['duration']==pytest.approx(.5,abs=1e-6)
    media.frame(isolated,10,sample)
    assert center_color(sample)==0
    prepared=tmp_path/'prepared.mp4'
    media.prepare(source,0,.5,4,24,prepared)
    assert media.facts(prepared)['duration']==pytest.approx(4,abs=1e-6)
    media.frame(prepared,10,sample)
    assert center_color(sample)==0


@pytest.mark.parametrize(('duration','seconds'), [(1.4, 4), (5, 5)])
def test_reference_audio_follows_reference_video_clock(tmp_path, duration, seconds):
    from array import array
    import subprocess

    source = tmp_path / 'source.mp4'
    reference = tmp_path / 'reference.mp4'
    # Sound before/after the selected interval must not bleed in. Within it
    # a short tone starts at 40% and ends at 60% of the selected duration.
    end = 1 + duration
    gate = f'lt(t,0.9)+between(t,{1+.4*duration},{1+.6*duration})+gt(t,{end+.1})'
    media.ffmpeg('-f','lavfi','-i','testsrc2=size=160x96:rate=30','-f','lavfi','-i',
        f'sine=frequency=440:sample_rate=48000:duration={end+.5}', '-t',end+.5,
        '-af',f"volume=enable='not({gate})':volume=0",'-c:v','libx264','-c:a','aac',source)
    media.prepare(source, 1, end, seconds, 24, reference)
    assert media.facts(reference)['duration'] == pytest.approx(seconds, abs=1/24)
    sound = array('h', subprocess.check_output(['ffmpeg','-v','error','-i',str(reference),
        '-map','0:a:0','-ac','1','-ar','8000','-f','s16le','pipe:1']))
    assert len(sound)/8000 == pytest.approx(seconds, abs=.03)
    def peak(start,end):
        return max(map(abs,sound[int(start*8000):int(end*8000)]))
    assert peak(0,.32*seconds) < 200
    assert peak(.46*seconds,.54*seconds) > 1500
    assert peak(.7*seconds,seconds) < 200


def test_whole_action_speed_round_trip_and_audio(tmp_path):
    source=tmp_path/'source.mp4';fixture_media(source)
    prepared=tmp_path/'prepared.mp4';restored=tmp_path/'restored.mp4'
    media.prepare(source,0,.8,4,25,prepared)
    assert abs(media.facts(prepared)['duration']-4)<.041
    media.restore(prepared,.8,4,25,restored)
    assert abs(media.facts(restored)['duration']-.8)<.041
    output=tmp_path/'result.mp4'
    media.compose(source,[(0,.8,restored,False)],25,160,96,output,tmp_path)
    from opendirector.media.probe import probe_file
    assert probe_file(output,'video')['hasAudio']
    assert abs(media.facts(output)['duration']-.8)<.041
    with pytest.raises(ProjectError):
        media.restore(source,.8,4,25,tmp_path/'bad.mp4')


@pytest.mark.parametrize('tail_frames', [4, 5])
def test_duration_restoration_trims_short_generated_tail_without_retiming(tmp_path, tail_frames):
    raw = tmp_path / 'raw.mp4'
    restored = tmp_path / 'restored.mp4'
    media.ffmpeg('-f', 'lavfi', '-i', 'color=red:size=64x64:rate=24',
        '-vf', "drawbox=c=green:t=fill:enable='gte(t,4.5)',drawbox=c=blue:t=fill:enable='gte(t,5)'",
        '-frames:v', 120 + tail_frames, '-c:v', 'libx264', '-pix_fmt', 'yuv420p', raw)
    assert media.facts(raw)['duration'] == pytest.approx(5 + tail_frames / 24, abs=1e-6)
    if tail_frames == 5:
        with pytest.raises(ProjectError, match='实际时长'):
            media.restore(raw, 5, 5, 30, restored)
        assert not restored.exists()
        return
    media.restore(raw, 5, 5, 30, restored)
    info = media.facts(restored)
    assert info['duration'] == pytest.approx(5, abs=1e-6)
    assert len(info['times']) == 150
    sample = tmp_path / 'sample.png'
    for at, color in [(4.4, 0), (4.6, 1), (info['times'][-1], 1)]:
        media.frame(restored, at, sample)
        assert center_color(sample) == color


def test_variable_frame_rate_scene_cut_uses_actual_presentation_timestamp(tmp_path):
    source=tmp_path/'vfr.mp4'
    media.ffmpeg('-f','lavfi','-i','color=red:size=64x64:rate=10:duration=0.5',
        '-f','lavfi','-i','color=blue:size=64x64:rate=10:duration=0.5',
        '-filter_complex',"[0:v][1:v]concat=n=2:v=1:a=0,setpts='if(lt(N,5),PTS,PTS+0.5/TB)'",
        '-fps_mode','vfr','-c:v','libx264','-pix_fmt','yuv420p',source)
    info,segments=media.detect(source)
    assert abs(info['times'][5]-1)<1e-8
    assert [(s['start'],s['end']) for s in segments]==[(0,1),(1,1.5)]


class Provider:
    def __init__(self,content):
        self.content,self.calls=content,[]
    def validate(self,*args):
        pass
    async def generate(self,config,task,submitted,**kwargs):
        self.calls.append(task)
        await submitted('fixture-remote')
        if task['kind']=='image':
            from io import BytesIO
            from PIL import Image
            size = tuple(map(int, task['parameters']['size'].split('x')))
            data=BytesIO();Image.new('RGB',size,'green').save(data,'PNG')
            return 'png',data.getvalue()
        return 'mp4',self.content


def setup(project,tmp_path):
    store,pid,session=project
    configs=ModelConfigs(store.local.repository)
    agent=configs.save('agent','http://127.0.0.1:12345/v1','fixture-multimodal','',connection_type='self_hosted',protocol='openai',auth_mode='none',input_modalities=['text','image'])
    video=configs.save('video','http://127.0.0.1:12345/v1','FastH3','',connection_type='self_hosted',protocol='vllm_omni',auth_mode='none',video_adapter='fasth3',video_capabilities={'outputs':[{'resolution':'480P','durations':[4,6]}],'defaultDuration':4,'dimensionStep':32})
    prepared=tmp_path/'generated.mp4';fixture_media(prepared,4)
    provider=Provider(prepared.read_bytes())
    generation=CreationGeneration(store,configs,provider)
    service=CharacterWorkshop(store,generation)
    eid,nid=uuid4(),uuid4()
    receipt=send(store,pid,'creation.batch',session=session,operations=[
        dict(type='editor.create',payload=dict(document=dict(id=eid,projectId=pid,kind='character_workshop',data={}))),
        dict(type='canvas.show',payload=dict(item=dict(id=nid,projectId=pid,kind='character_workshop',binding=dict(role='editor',objectRef=dict(id=eid,kind='character_workshop'))))),
    ])
    assert receipt.status=='applied',receipt
    doc=service.get(pid,eid)
    source=tmp_path/'source.mp4';fixture_media(source)
    ref=service.stage(pid,doc,source,uuid4())
    image=tmp_path/'character.png'
    from PIL import Image
    Image.new('RGB',(64,64),'red').save(image)
    picture=service.stage(pid,doc,image,uuid4())
    cid=uuid4()
    data={**doc.data.model_dump(),'source':ref,'analysisModelId':agent['id'],'videoModelId':video['id'],
          'characters':[dict(id=cid,name='Target',images=[picture],mainImageId=picture.assetId)]}
    doc=service.save(doc,data,session=session)
    return service,generation,provider,doc,cid


@pytest.mark.anyio
@pytest.mark.parametrize(('fault','code'), [
    ('connection', 'workshop_analysis_connect'),
    ('timeout', 'workshop_analysis_timeout'),
    ('budget', 'workshop_analysis_budget'),
    ('unauthorized', 'workshop_analysis_auth'),
    ('bad_gateway', 'workshop_analysis_response'),
    ('malformed', 'workshop_analysis_response'),
    ('length', 'workshop_analysis_incomplete'),
    ('partial_json', 'workshop_analysis_incomplete'),
    ('recovered', None),
    ('unresolved', 'workshop_analysis'),
])
async def test_analysis_transport_failure_reports_its_cause(project,tmp_path,monkeypatch,fault,code):
    import httpx
    from opendirector.application import character_workshop as module
    from opendirector.domain.creation.character_workshop import WorkshopRun
    from opendirector.integrations.model_adapters import OpenAIChat
    service,generation,provider,doc,cid=setup(project,tmp_path)
    payloads=[]
    if fault in {'length', 'recovered'}:
        analyzer=generation.configs.save('agent','https://api.minimax.cn/v1','MiniMax-M3.1-Flash','fixture-key',
            connection_type='api',protocol='openai',input_modalities=['text','image'])
        doc=service.save(doc,{**doc.data.model_dump(),'analysisModelId':analyzer['id']})
    def model(request):
        payloads.append(json.loads(request.content))
        if fault in {'length', 'recovered'} and (len(payloads)==1 or fault=='length'):
            return httpx.Response(200,json={'choices':[{'finish_reason':'length','message':{'content':'{"objects":['}}]})
        if fault == 'partial_json':
            return httpx.Response(200,json={'choices':[{'message':{'content':'{"objects":['}}]})
        if fault in {'recovered','unresolved'}:
            content=json.dumps({'objects':[],'unresolvedIssues':['Unclear'] if fault=='unresolved' else []})
            return httpx.Response(200,json={'choices':[{'finish_reason':'stop','message':{'content':content}}]})
        if fault == 'connection':
            raise httpx.ConnectError('connection refused', request=request)
        if fault == 'timeout':
            raise httpx.ReadTimeout('response timed out', request=request)
        if fault == 'budget':
            return httpx.Response(400,json={'error': {'code': 400, 'message': 'The decoder prompt contains a(n) video item with 4400 embedding tokens, which exceeds the pre-allocated encoder cache size 4096.'}})
        if fault == 'unauthorized':
            return httpx.Response(401)
        if fault == 'bad_gateway':
            return httpx.Response(502)
        return httpx.Response(200,json={'choices': [{'message': {'content': [1]}}]})
    adapter=OpenAIChat(transport=httpx.MockTransport(model))
    monkeypatch.setattr(module,'adapter_for',lambda config: adapter)
    base=service.get(doc.projectId,doc.id).data.model_dump()
    doc=service.save(service.get(doc.projectId,doc.id),{**base,'duration':.8,
        'segments':[dict(id=uuid4(),start=0,end=.8,intent='replace')]})
    row=WorkshopRun(id=uuid4(),segmentId=doc.data.segments[0].id,kind='video',source=doc.data.source,
        segment=doc.data.segments[0],characters=doc.data.characters,modelConfigId=doc.data.videoModelId,
        analysisModelId=doc.data.analysisModelId,generationSeconds=4)
    # The analysis persists its sampled frames, so the run must exist first.
    doc=service.save(service.get(doc.projectId,doc.id),{**doc.data.model_dump(),
        'runs':[row.model_dump(mode='json')]})
    folder=tmp_path/'run'
    folder.mkdir()
    service.copy(doc.projectId,doc.data.source,folder/'source.mp4')
    try:
        if code:
            with pytest.raises(ProjectError) as failure:
                await service.analyze(doc,row,folder)
            assert failure.value.code == code
        else:
            analysis,_=await service.analyze(doc,row,folder)
            assert json.loads(analysis)['objects']==[]
        assert len(payloads)==(2 if fault in {'length','partial_json','recovered'} else 1)
        if fault in {'length','recovered'}:
            assert [p['max_completion_tokens'] for p in payloads]==[8192,16384]
            assert all(p['reasoning_effort']=='high' and p['reasoning_split'] and 'max_tokens' not in p for p in payloads)
            assert payloads[0]['messages']==payloads[1]['messages']
        assert not provider.calls
    finally:
        await service.close();await generation.close()



@pytest.mark.anyio
async def test_candidates_are_deletable(project,tmp_path):
    service,generation,provider,doc,cid=setup(project,tmp_path)
    pid=doc.projectId
    base=service.get(pid,doc.id).data.model_dump()
    doc=service.save(service.get(pid,doc.id),{**base,'duration':.8,
        'segments':[dict(id=uuid4(),start=0,end=.8,intent='replace')]})
    segment=doc.data.segments[0].model_dump(mode='json')
    runs=[dict(id=uuid4(),segmentId=segment['id'],kind='video',status='succeeded',
        source=doc.data.source,segment=segment,characters=doc.data.characters,
        modelConfigId=doc.data.videoModelId,analysisModelId=doc.data.analysisModelId,
        generationSeconds=4,result=doc.data.source) for _ in range(7)]
    current=service.save(service.get(pid,doc.id),{**doc.data.model_dump(),'runs':runs})
    assert len(current.data.runs)==7
    # Deleting one candidate removes only that execution record.
    target=current.data.runs[-1]
    after=await service.action(pid,doc.id,dict(action='deleteRun',operationId=str(uuid4()),
        revision=service.get(pid,doc.id).revision,runId=str(target.id)),project[2])
    assert target.id not in {r.id for r in after.data.runs}
    assert len(after.data.runs)==6
    assert all(r.result for r in after.data.runs)


@pytest.mark.anyio
async def test_generation_capacity_confirms_exact_successes_after_dropping_failures(project, tmp_path, monkeypatch):
    service, generation, _, doc, cid = setup(project, tmp_path)
    async def action(name, **fields):
        current = service.get(doc.projectId, doc.id)
        return await service.action(doc.projectId, doc.id, dict(
            action=name, operationId=str(uuid4()), revision=current.revision, **fields), project[2])

    detected = await action('detect')
    sid = str(detected.data.segments[0].id)
    anchored = await action('anchor', segmentId=sid, characterId=str(cid), time=.2,
                            box=dict(x=.1, y=.1, width=.5, height=.5))
    row = await service.prepare_run(anchored, anchored.data.segments[0], {'action':'generate'}, 'video', uuid4())
    statuses = ['succeeded'] * 4 + ['binding_warning', 'failed', 'cancelled']
    candidates = [row.model_copy(update={'id': uuid4(), 'status': status,
                  'result': doc.data.source if status == 'succeeded' else None}) for status in statuses]
    # Exercise admission and persistence without starting paid generation.
    monkeypatch.setattr(service, 'launch', lambda *_: None)
    try:
        service.save(anchored, {**anchored.data.model_dump(), 'runs': candidates})
        admitted = await action('generate', segmentId=sid)
        assert [r.id for r in admitted.data.runs[:-1]] == [r.id for r in candidates[:4]]
        success = admitted.data.runs[-1].model_copy(update={'status':'succeeded','result': doc.data.source})
        full = service.save(admitted, {**admitted.data.model_dump(), 'runs': (*admitted.data.runs[:-1], success)})
        with pytest.raises(ProjectError) as blocked:
            await action('generate', segmentId=sid, discardRunIds=[str(candidates[1].id)])
        assert blocked.value.code == 'workshop_discard_confirmation'
        assert service.get(doc.projectId, doc.id) == full
        confirmed = await action('generate', segmentId=sid, discardRunIds=[str(candidates[0].id)])
        assert [r.candidateNumber for r in confirmed.data.runs] == [2, 3, 4, 8, 9]
    finally:
        await service.close()
        await generation.close()


@pytest.mark.anyio
async def test_workshop_materials_become_canvas_nodes_with_edges(project,tmp_path):
    service,generation,provider,doc,cid=setup(project,tmp_path)
    pid=doc.projectId
    state=service.projects.snapshot(pid)
    data=doc.data
    picture=data.characters[0].images[0]
    nodes=[i for i in state.canvasItems if i.binding.role=='material']
    assert len(nodes)==2
    video=next(i for i in nodes if i.kind=='video')
    image=next(i for i in nodes if i.kind=='image')
    assert video.binding.objectRef==data.source and image.binding.objectRef==picture
    slots={value.slotId:value for value in doc.inputConnections}
    assert set(slots)=={'source',str(picture.assetId)}
    assert slots['source'].sourceId==video.id
    assert slots[str(picture.assetId)].sourceId==image.id
    # Re-saving keeps a single node and edge per material.
    again=service.save(doc,doc.data.model_dump(mode='json'))
    assert len([i for i in service.projects.snapshot(pid).canvasItems if i.binding.role=='material'])==2
    assert len(again.inputConnections)==2
    # An asset already on the canvas is linked instead of duplicated.
    extra=tmp_path/'extra.png'
    from PIL import Image
    Image.new('RGB',(32,32),'green').save(extra)
    reference=service.stage(pid,doc,extra,uuid4())
    existing=uuid4()
    assert send(service.projects,pid,'creation.batch',session=project[2],operations=[dict(
        type='canvas.show',payload=dict(item=dict(id=existing,projectId=pid,kind='image',title='Existing',
            position=dict(x=10,y=10),binding=dict(role='material',objectRef=reference))))]).status=='applied'
    current=service.get(pid,doc.id)
    saved=service.save(current,{**current.data.model_dump(mode='json'),'characters':[
        {**current.data.characters[0].model_dump(mode='json'),'images':[*current.data.characters[0].images,reference]}]})
    connection=next(value for value in saved.inputConnections if value.slotId==str(reference.assetId))
    assert connection.sourceId==existing
    assert len([i for i in service.projects.snapshot(pid).canvasItems
                if i.binding.role=='material' and i.binding.objectRef.assetId==reference.assetId])==1


@pytest.mark.anyio
async def test_anchor_box_can_be_resized_without_reextracting_its_frame(project,tmp_path,monkeypatch):
    from pydantic import ValidationError
    service,generation,provider,doc,cid=setup(project,tmp_path)
    pid,eid=doc.projectId,doc.id
    # Scene detection and frame sampling belong to other tests; this one covers
    # adjusting an already accepted selection, so extraction is a fixed still.
    def still(path,time,out,**kwargs):
        from PIL import Image
        Image.new('RGB',(64,64),'blue').save(out)
        return time
    monkeypatch.setattr('opendirector.application.character_workshop.media.frame',still)
    async def action(name,**extra):
        current=service.get(pid,eid)
        return await service.action(pid,eid,dict(action=name,operationId=str(uuid4()),revision=current.revision,**extra),project[2])
    doc=service.save(doc,{**doc.data.model_dump(mode='json'),'duration':3.2,'fps':25,'width':160,'height':288,
        'segments':[dict(id=str(uuid4()),start=0,end=3.2,intent='replace',bindings=[])]},session=project[2])
    sid=str(doc.data.segments[0].id)
    doc=await action('anchor',segmentId=sid,characterId=str(cid),time=.2,box=dict(x=.1,y=.1,width=.5,height=.8))
    anchor=doc.data.segments[0].bindings[0].anchors[0]
    doc=await action('anchorBox',segmentId=sid,anchorId=str(anchor.id),box=dict(x=.2,y=.15,width=.4,height=.6))
    saved=doc.data.segments[0].bindings[0].anchors[0]
    assert (saved.id,saved.frame)==(anchor.id,anchor.frame)
    assert (saved.x,saved.y,saved.width,saved.height)==(pytest.approx(.2),pytest.approx(.15),pytest.approx(.4),pytest.approx(.6))
    assert doc.data.segments[0].adoptedRunId is None
    with pytest.raises(ProjectError):
        await action('anchorBox',segmentId=sid,anchorId=str(uuid4()),box=dict(x=.2,y=.15,width=.4,height=.6))
    with pytest.raises(ValidationError,match='Selection exceeds the video image'):
        await action('anchorBox',segmentId=sid,anchorId=str(anchor.id),box=dict(x=.8,y=.5,width=.5,height=.2))


@pytest.mark.anyio
@pytest.mark.parametrize('different_targets,same_person', [(False, True), (True, True), (False, False)])
async def test_analysis_groups_same_person_into_one_subject(project,tmp_path,monkeypatch,different_targets,same_person):
    service,generation,provider,doc,cid=setup(project,tmp_path)
    pid,eid=doc.projectId,doc.id
    async def action(name,**extra):
        current=service.get(pid,eid)
        return await service.action(pid,eid,dict(action=name,operationId=str(uuid4()),revision=current.revision,**extra),project[2])
    from opendirector.integrations.model_adapters import OpenAIChat
    analysis_calls=[]
    async def chat(self,config,request):
        if response := writer_response(request):
            return response
        analysis_calls.append(request)
        instruction=request.messages[0]['content'][0]['text']
        assert 'samePersonGroups' in instruction
        mappings=json.loads(instruction.split('User mapping: ')[1].split('. Internal scene cuts:')[0])
        return json.dumps(dict(objects=[dict(sourceObjectId=m['sourceObjectId'],targetCharacterId=m['targetCharacterId'],
            anchorIds=[a['id'] for a in m['anchors']],sourceDescription='Source person',targetDescription='Target person',
            temporalObservations=[]) for m in mappings],samePersonGroups=[[m['sourceObjectId'] for m in mappings]] if same_person else [],unresolvedIssues=[]))
    monkeypatch.setattr(OpenAIChat,'chat',chat)
    try:
        doc=await action('detect');sid=str(doc.data.segments[0].id)
        target_id=uuid4() if different_targets else cid
        if different_targets:
            doc=service.save(doc,{**doc.data.model_dump(),'characters':[*doc.data.characters,
                doc.data.characters[0].model_copy(update={'id':target_id,'name':'Other target'})]},session=project[2])
        box=dict(x=.1,y=.1,width=.5,height=.8)
        await action('anchor',segmentId=sid,characterId=str(cid),time=.2,box=box,sourceName='First')
        doc=await action('anchor',segmentId=sid,characterId=str(target_id),time=.6,box=box,sourceName='Second')
        first,second=doc.data.segments[0].bindings
        if different_targets:
            with pytest.raises(ProjectError) as conflict:
                await action('nameAnchor',segmentId=sid,anchorId=str(second.anchors[0].id),sourceName='First')
            assert conflict.value.code=='workshop_binding_conflict'
        await action('generate' if different_targets else 'prompt',segmentId=sid)
        await asyncio.wait_for(asyncio.gather(*list(service.workers.values())),30)
        result=service.get(pid,eid).data.runs[-1]
        if different_targets:
            assert result.status=='binding_warning' and result.error=='workshop_binding_conflict'
            assert not result.prompt and not result.jobId and not provider.calls
            warning_id=result.id
            await action('resume',runId=str(warning_id))
            await asyncio.wait_for(asyncio.gather(*list(service.workers.values())),30)
            result=service.get(pid,eid).data.runs[-1]
            assert result.id==warning_id and result.status=='succeeded',result.error
            assert result.continueBindingConflict and len(provider.calls)==1
            assert len(json.loads(result.analysis)['objects'])==2 and '<Subject 4>' in result.prompt
            await action('resume',runId=str(warning_id))
            assert len(provider.calls)==1
            await action('generate',segmentId=sid)
            await asyncio.wait_for(asyncio.gather(*list(service.workers.values())),30)
            fresh=service.get(pid,eid).data.runs[-1]
            assert fresh.id!=warning_id and fresh.status=='binding_warning'
            assert not fresh.continueBindingConflict and not fresh.jobId and len(provider.calls)==1
        elif not same_person:
            assert result.status=='succeeded' and not provider.calls
            assert len(json.loads(result.analysis)['objects'])==2
        else:
            assert result.status=='succeeded',result.error
            [person]=json.loads(result.analysis)['objects']
            assert set(person['anchorIds'])=={str(first.anchors[0].id),str(second.anchors[0].id)}
            assert '<Subject 3>' not in result.prompt
            doc=await action('nameAnchor',segmentId=sid,anchorId=str(second.anchors[0].id),sourceName='First')
            [binding]=doc.data.segments[0].bindings
            assert binding.name=='First' and len(binding.anchors)==2
            assert not provider.calls
        assert len(analysis_calls)==(2 if different_targets else 1)
    finally:
        await service.close();await generation.close()


@pytest.mark.anyio
async def test_durable_direct_generation_candidates_adoption_export_and_recovery(project,tmp_path,monkeypatch):
    service,generation,provider,doc,cid=setup(project,tmp_path)
    pid,eid=doc.projectId,doc.id
    async def action(name,**extra):
        current=service.get(pid,eid)
        return await service.action(pid,eid,dict(action=name,operationId=str(uuid4()),revision=current.revision,**extra),project[2])
    try:
        doc=await action('detect')
        assert len(doc.data.segments)==1
        sid=str(doc.data.segments[0].id)
        doc=await action('anchor',segmentId=sid,characterId=str(cid),time=.2,box=dict(x=.1,y=.1,width=.5,height=.8))
        binding=doc.data.segments[0].bindings[0]
        with pytest.raises(ProjectError):
            await action('anchor',segmentId=sid,characterId=str(cid),bindingId=str(uuid4()),time=.4,box=dict(x=.1,y=.1,width=.5,height=.5))
        assert len(service.get(pid,eid).data.segments[0].bindings)==1
        doc=await action('anchor',segmentId=sid,characterId=str(cid),bindingId=str(binding.id),time=.6,box=dict(x=.2,y=.1,width=.5,height=.8))
        assert len(doc.data.segments[0].bindings)==1 and len(doc.data.segments[0].bindings[0].anchors)==2
        doc=await action('export')
        fallback=next(a for a in service.projects.snapshot(pid).assets if a.id==doc.data.export.assetId)
        assert fallback.provenance.sources==(doc.data.source,)
        async def chat(config,request):
            if response := writer_response(request):
                return response
            mappings=json.loads(request.messages[0]['content'][0]['text'].split('User mapping: ')[1].split('. Internal scene cuts:')[0])
            return json.dumps(dict(objects=[dict(sourceObjectId=m['sourceObjectId'],targetCharacterId=m['targetCharacterId'],
                anchorIds=[a['id'] for a in m['anchors']],sourceDescription='Selected person wearing a blue jacket',targetDescription='A person with dark hair and a white shirt',temporalObservations=[]) for m in mappings],preservationRules=[],unresolvedIssues=[]))
        from opendirector.integrations.model_adapters import OpenAIChat
        monkeypatch.setattr(OpenAIChat,'chat',lambda self,config,request:chat(config,request))
        operation=dict(action='generate',operationId=str(uuid4()),revision=doc.revision,segmentId=sid)
        await service.action(pid,eid,operation,project[2])
        await asyncio.wait_for(asyncio.gather(*list(service.workers.values())),30)
        doc=service.get(pid,eid)
        row=doc.data.runs[-1]
        assert row.status=='succeeded',(row.error,store_jobs(service,pid))
        assert row.generationSeconds==4 and row.result and row.raw
        from opendirector.domain.creation.character_workshop import WorkshopRun
        legacy = row.model_dump(mode='json'); legacy.pop('analysisVersion',None); legacy.pop('analysisCacheRunId',None)
        assert WorkshopRun.model_validate(legacy).model_dump(mode='json') == legacy
        assert not doc.data.segments[0].adoptedRunId
        assert len(provider.calls)==1
        task=provider.calls[0]
        assert len(task['referenceIds'])==2 and task['referenceRoles'][0]['role']=='reference'
        await service.action(pid,eid,operation,project[2])
        assert len(provider.calls)==1
        with pytest.raises(ProjectError):
            await service.action(pid,eid,{**operation,'segmentId':str(uuid4())},project[2])
        doc=await action('adopt',segmentId=sid,runId=str(row.id))
        export_request=dict(action='export',operationId=str(uuid4()),revision=doc.revision)
        doc=await service.action(pid,eid,export_request,project[2])
        assert doc.data.export
        snapshot=service.projects.snapshot(pid)
        owner=next(i for i in snapshot.canvasItems if i.kind=='character_workshop')
        output=next(i for i in snapshot.canvasItems if i.kind=='video' and i.binding.objectRef==doc.data.export)
        assert output.binding.role=='material' and output.binding.objectRef==doc.data.export
        asset=next(a for a in snapshot.assets if a.id==doc.data.export.assetId)
        assert asset.provenance.sourceItemId==owner.id and asset.provenance.editorDocumentId==eid
        assert (output.width,output.height)==(352,211)
        assert await service.action(pid,eid,export_request,project[2])==doc
        assert len([i for i in service.projects.snapshot(pid).canvasItems if i.kind=='video' and i.binding.objectRef==doc.data.export])==1
        # Restart reads actual persisted editor, immutable inputs and adopted candidate.
        restarted=CharacterWorkshop(service.projects,generation)
        assert restarted.get(pid,eid)==doc
        from opendirector.infrastructure.creation_projects import CreationProjects
        from opendirector.infrastructure.local_projects import LocalProjects
        reopened = CreationProjects(LocalProjects(service.projects.local.repository))
        assert reopened.snapshot(pid).editorDocuments == service.projects.snapshot(pid).editorDocuments
        assert reopened.snapshot(pid).canvasItems == snapshot.canvasItems
        # Retry postprocessing without paying for or submitting another model job.
        doc=service.get(pid,eid)
        service.save(doc,{**doc.data.model_dump(), 'segments':[s.model_copy(update={'adoptedRunId':None}) for s in doc.data.segments]})
        service.update_run(pid,eid,row.id,status='failed',result=None)
        await action('resume',runId=str(row.id))
        await asyncio.wait_for(asyncio.gather(*list(service.workers.values())),30)
        assert service.get(pid,eid).data.runs[-1].status=='succeeded'
        assert len(provider.calls)==1
        # Remove adoption before intentionally invalidating a candidate.
    finally:
        await service.close();await generation.close()


@pytest.mark.anyio
@pytest.mark.parametrize('on_failure', [None, 'retry', 'skip'])
async def test_one_step_keyframes_share_clip_analysis_and_keep_unedited_previews(project, tmp_path, monkeypatch, on_failure):
    service, generation, provider, doc, cid = setup(project, tmp_path)
    from opendirector.integrations.generation_errors import provider_failure
    from opendirector.integrations.model_adapters import OpenAIChat
    analyzer = generation.configs.save('agent', 'http://127.0.0.1:12345/v1', 'Qwen3.8-27B', '',
        connection_type='self_hosted', protocol='openai', auth_mode='none', input_modalities=['text', 'image'])
    image = generation.configs.save('image', 'http://127.0.0.1:12345/v1', 'MiniMax-H3-Image', '',
        connection_type='self_hosted', protocol='openai', auth_mode='none')
    doc = service.save(doc, {**doc.data.model_dump(), 'imageModelId': image['id'], 'analysisModelId': analyzer['id']})
    analyses, writes = [], []

    async def chat(self, config, request):
        if response := writer_response(request):
            task, payload = writer_fixture(request)
            parts = request.messages[0]['content']
            assert not any(part['type'] == 'video_url' for part in parts)
            if task == 'keyframe':
                assert sum(part['type'] == 'image_url' for part in parts) == 2 * len(payload['entries']) + 1
                assert all(entry['basePicture'] == 1 and entry['locatorPicture'] == 2 for entry in payload['entries'])
            else:
                assert len(parts) == 1 and payload['inputSeconds'] == 4
            writes.append((task, payload))
            return response
        parts = request.messages[0]['content']
        analyses.append(parts)
        assert sum(part['type'] == 'video_url' for part in parts) == 1
        instruction = parts[0]['text']
        mappings = json.loads(instruction.split('User mapping: ')[1].split('. Internal scene cuts:')[0])
        return json.dumps(dict(objects=[dict(sourceObjectId=m['sourceObjectId'], targetCharacterId=m['targetCharacterId'],
            anchorIds=[a['id'] for a in m['anchors']], sourceDescription='Original person', targetDescription=f'Dark hair, analysis {len(analyses)}',
            temporalObservations=[], anchorPoses=[dict(anchorId=a['id'],
                description='standing and leaning on the railing' if a['clipTime'] < 2 else 'standing without leaning')
                for a in m['anchors']]) for m in mappings], samePersonGroups=[], unresolvedIssues=[]))

    async def action(name, **fields):
        current = service.get(doc.projectId, doc.id)
        return await service.action(doc.projectId, doc.id, dict(action=name, operationId=str(uuid4()),
            revision=current.revision, language='en', **fields), project[2])

    async def finish():
        await asyncio.wait_for(asyncio.gather(*list(service.workers.values())), 30)
        return service.get(doc.projectId, doc.id).data.runs

    generate = provider.generate
    failed = False

    async def sometimes_fail(config, task, submitted, **kwargs):
        nonlocal failed
        if on_failure and not failed and task['kind'] == 'image' and 'standing without leaning' in task['prompt']:
            failed = True
            raise provider_failure({'error': {'code': 'fixture_rejected'}}, stage='submit', http_status=400)
        return await generate(config, task, submitted, **kwargs)

    monkeypatch.setattr(OpenAIChat, 'chat', chat)
    monkeypatch.setattr(provider, 'generate', sometimes_fail)
    try:
        detected = await action('detect')
        sid = str(detected.data.segments[0].id)
        marked = await action('anchor', segmentId=sid, characterId=str(cid), time=.2,
            box=dict(x=.1, y=.1, width=.5, height=.5))
        binding = marked.data.segments[0].bindings[0]
        await action('anchor', segmentId=sid, bindingId=str(binding.id), characterId=str(cid), time=.6,
            box=dict(x=.2, y=.1, width=.5, height=.5))
        additional_rules = 'Add a mole on the right cheek.'
        current = service.get(doc.projectId, doc.id)
        service.save(current, {**current.data.model_dump(), 'segments': [
            {**s.model_dump(), 'rules': additional_rules} if str(s.id) == sid else s.model_dump()
            for s in current.data.segments
        ]}, session=project[2])
        admitted = await action('generate', segmentId=sid, useKeyframePreviews=True)
        parent_id = admitted.data.runs[-1].id
        runs = await finish()
        video = next(r for r in runs if r.id == parent_id)
        if on_failure:
            assert video.status == 'failed' and video.error == 'workshop_keyframe_failed'
            assert not any(call['kind'] == 'video' for call in provider.calls)
            await action('resume', runId=str(video.id), skipFailedKeyframes=on_failure == 'skip')
            runs = await finish()
            video = next(r for r in runs if r.id == parent_id)
        previews = [r for r in runs if r.keyframeOnly and r.status == 'succeeded']
        assert video.status == 'succeeded', (video.error, [(r.status, r.error) for r in runs])
        assert len(analyses) == (2 if on_failure == 'retry' else 1)
        assert len(previews) == (1 if on_failure == 'skip' else 2)
        assert [(task, len(payload['entries'])) for task, payload in writes] == (
            [('video', 1), ('keyframe', 2)] + ([('video', 1), ('keyframe', 1)] if on_failure == 'retry' else []))
        assert 'video writing fixture' in video.prompt
        assert 'keyframe writing fixture 1' in previews[0].prompt
        assert all(f'Additional replacement rules: {additional_rules}' in call['prompt']
                   for call in provider.calls if call['kind'] == 'image')
        assert video.frameReferenceRunIds == tuple(r.id for r in previews)
        assert 'standing and leaning on the railing' in previews[0].prompt
        assert 'standing without leaning' not in previews[0].prompt
        assert 'standing and leaning on the railing' in video.prompt
        if on_failure == 'retry':
            assert 'analysis 1' in previews[0].prompt and 'analysis 2' in previews[1].prompt and 'analysis 2' in video.prompt
        job = generation.get_job(doc.projectId, video.jobId)
        assert [r.asset for r in job.inputSnapshot.references[-len(previews):]] == [r.result for r in previews]
        assert '<Picture 2>' in video.prompt
        if not on_failure:
            assert 'standing without leaning' in previews[1].prompt and '<Picture 3>' in video.prompt
            await action('frame', segmentId=sid, anchorId=str(previews[0].previewAnchorId), useKeyframePreviews=True)
            regenerated = (await finish())[-1]
            assert regenerated.status == 'succeeded' and regenerated.keyframeOnly
            assert 'analysis 2' in regenerated.prompt
            assert f'Additional replacement rules: {additional_rules}' in provider.calls[-1]['prompt']
            await action('generate', segmentId=sid, useKeyframePreviews=True)
            second = (await finish())[-1]
            assert len(analyses) == 3 and 'analysis 3' in second.prompt
            assert [call['kind'] for call in provider.calls].count('image') == 3
            assert second.status == 'succeeded' and second.frameReferenceRunIds == (regenerated.id, previews[1].id)
            assert video.frameReferenceRunIds == (previews[0].id, previews[1].id)
            await action('generate', segmentId=sid, useKeyframePreviews=False)
            unassisted = (await finish())[-1]
            assert unassisted.status == 'succeeded' and not unassisted.frameReferenceRunIds
            assert unassisted.frameReferenceRunId is None
            unassisted_job = generation.get_job(doc.projectId, unassisted.jobId)
            assert [r.asset.kind for r in unassisted_job.inputSnapshot.references] == ['video', 'image']
            assert 'Keyframe appearance reference' not in unassisted.prompt
            assert len(analyses) == 4 and 'analysis 4' in unassisted.prompt
            assert [task for task, _ in writes] == ['video', 'keyframe', 'keyframe', 'video', 'video']
            assert writes[-1][1]['plannedKeyframes'] == []
            await action('anchor', segmentId=sid, bindingId=str(binding.id), characterId=str(cid), time=.45,
                box=dict(x=.25, y=.1, width=.5, height=.5))
            admitted = await action('generate', segmentId=sid, useKeyframePreviews=True)
            expanded_id = admitted.data.runs[-1].id
            expanded = next(r for r in await finish() if r.id == expanded_id)
            first, new, last = expanded.frameReferenceRunIds
            assert (first, last) == (regenerated.id, previews[1].id) and new not in {first, last}
            assert len(analyses) == 5 and 'analysis 5' in expanded.prompt
            assert 'analysis 5' in next(r for r in service.get(doc.projectId, doc.id).data.runs if r.id == new).prompt
            assert [call['kind'] for call in provider.calls].count('image') == 4
            deleted = await action('deleteRun', runId=str(regenerated.id))
            assert not any(r.keyframeOnly and r.previewTime == regenerated.previewTime and not r.candidateHidden
                           for r in deleted.data.runs)
            assert next(r for r in deleted.data.runs if r.id == expanded.id).frameReferenceRunIds == (first, new, last)
            await action('generate', segmentId=sid, useKeyframePreviews=True)
            runs = await finish()
            next_video = [r for r in runs if r.kind == 'video'][-1]
            updated, same_new, same_last = next_video.frameReferenceRunIds
            assert next_video.status == 'succeeded' and updated not in {first, previews[0].id}
            assert (same_new, same_last) == (new, last)
            assert len(analyses) == 6 and 'analysis 6' in next_video.prompt
            assert [call['kind'] for call in provider.calls].count('image') == 5
    finally:
        await service.close()
        await generation.close()


def store_jobs(service,pid):
    return [j.model_dump(mode='json') for j in service.projects.snapshot(pid).jobs]


@pytest.mark.anyio
@pytest.mark.parametrize(('index','outside','analyzer_model'),[(0,False,None),(1,False,None),(1,True,None),(1,False,'Qwen3.8-27B'),(1,True,'Qwen3.8-27B'),(1,False,'Qwen3.8-Max')])
async def test_analysis_and_generation_use_only_selected_interval(project,tmp_path,monkeypatch,index,outside,analyzer_model):
    import base64
    from io import BytesIO
    from PIL import Image
    service,generation,provider,doc,cid=setup(project,tmp_path)
    source=tmp_path/'shots.mp4';scene_colors(source,audio=True)
    ref=service.stage(doc.projectId,doc,source,uuid4())
    segments=[dict(id=uuid4(),start=i*.5,end=(i+1)*.5) for i in range(3)]
    data={**doc.data.model_dump(),'source':ref,'duration':1.5,'fps':30,'segments':segments}
    if analyzer_model:
        model=generation.configs.save('agent','http://127.0.0.1:12345/v1',analyzer_model,'',
            connection_type='self_hosted',protocol='openai',auth_mode='none',input_modalities=['text','image'])
        data['analysisModelId']=model['id']
    doc=service.save(doc,data,session=project[2])
    sid=str(doc.data.segments[index].id)
    async def action(name,**extra):
        current=service.get(doc.projectId,doc.id)
        return await service.action(doc.projectId,doc.id,dict(action=name,operationId=str(uuid4()),revision=current.revision,**extra),project[2])
    captured, writer_entries=[],[]
    async def chat(self,config,request):
        if response := writer_response(request):
            return response
        parts=request.messages[0]['content'];captured.append(parts)
        instructions=parts[0]['text']
        assert 'set openingView' in instructions
        mapping=json.loads(instructions.split('User mapping: ')[1].split('. Internal scene cuts:')[0])[0]
        if analyzer_model:
            assert mapping['anchors'][0]['clipTime']==pytest.approx(1.6,abs=1e-5)
            assert 'sourceTime' not in mapping['anchors'][0]
            observations=[dict(time=4.25,description='Outside interval')] if outside else [
                dict(time=2.731,description='Looks up'), dict(time=4,description='Keeps both feet planted')]
        else:
            observations=[dict(time=(index+1)*.5,description='Outside interval')] if outside else []
        return json.dumps(dict(objects=[dict(sourceObjectId=mapping['sourceObjectId'],targetCharacterId=mapping['targetCharacterId'],
            anchorIds=[a['id'] for a in mapping['anchors']],sourceDescription='Selected person',targetDescription='Target appearance',
            openingView='Back of head and shoulders',temporalObservations=observations)],unresolvedIssues=[]))
    from opendirector.integrations.model_adapters import OpenAIChat
    write = service.write_prompt_directions
    async def write_directions(row, task, payload, parts=()):
        writer_entries.extend(payload['entries'])
        return await write(row, task, payload, parts)
    monkeypatch.setattr(service,'write_prompt_directions',write_directions)
    monkeypatch.setattr(OpenAIChat,'chat',chat)
    try:
        await action('anchor',segmentId=sid,characterId=str(cid),time=index*.5+.2,box=dict(x=.1,y=.1,width=.5,height=.8))
        one_step = analyzer_model == 'Qwen3.8-Max'
        await action('generate',segmentId=sid,**({'useKeyframePreviews': False} if one_step else {}))
        await asyncio.wait_for(asyncio.gather(*list(service.workers.values())),30)
        row=service.get(doc.projectId,doc.id).data.runs[-1]
        assert len(captured)==1
        # Final image is the separate target reference.
        pictures=[part['image_url']['url'] for part in captured[0] if part['type']=='image_url']
        videos=[part['video_url']['url'] for part in captured[0] if part['type']=='video_url']
        if analyzer_model:
            assert len(videos)==1 and len(pictures)==2
            assert row.analysisVersion == ('character-workshop-shared-reference-video-v1' if one_step
                                           else 'character-workshop-reference-video-v1')
            assert not row.analysisFrames
            clip=tmp_path/'analyzed.mp4'
            clip.write_bytes(base64.b64decode(videos[0].split(',',1)[1]))
            analyzed=media.facts(clip)
            assert (analyzed['width'], analyzed['height'])==(160,96)
            times=analyzed['times']
            assert analyzed['duration']==pytest.approx(4,abs=1/24) and times[0]==0
            for timestamp in (times[0],times[-1]):
                frame=tmp_path/f'analyzed-{timestamp}.png'
                media.frame(clip,timestamp,frame)
                assert center_color(frame)==2
        else:
            assert not videos
            assert row.analysisVersion=='character-workshop-segment-frames-v7'
        for picture in pictures[:-1]:
            with Image.open(BytesIO(base64.b64decode(picture.split(',',1)[1]))) as image:
                rgb=image.convert('RGB').getpixel((image.width//2,image.height//2))
                assert max(range(3),key=lambda channel:rgb[channel]) == (0 if index==0 else 2)
        if outside:
            assert row.status=='needs_anchor'
            assert not provider.calls
        else:
            assert row.status=='succeeded',row.error
            assert row.prepared.assetId!=ref.assetId
            job=generation.get_job(doc.projectId,row.jobId)
            assert job.inputSnapshot.references[0].asset==row.prepared
            assert f'[{index*.5:.9f}, {(index+1)*.5:.9f})' in row.prompt
            assert 'Do not add a turn' in row.prompt
            assert 'Back of head and shoulders' in job.inputSnapshot.spec.prompt
            if analyzer_model:
                staged = tmp_path/'staged.mp4'
                service.copy(doc.projectId,row.prepared,staged)
                assert clip.read_bytes() == staged.read_bytes()
                observation = dict(time=2.731,description='Looks up')
                analysis = json.loads(row.analysis)
                assert analysis['timebase'] == 'reference-video'
                assert analysis['objects'][0]['temporalObservations'] == [observation]
                assert analysis['objects'][0]['endingObservations'] == ['Keeps both feet planted']
                assert writer_entries[0]['actions'] == [dict(inputTime=2.731,description='Looks up')]
                assert writer_entries[0]['endingObservations'] == ['Keeps both feet planted']
                assert 'At input time 2.731s' in row.prompt
                assert 'Near the end of <Video 1>, <Subject 1> follows this source observation wherever visible: Keeps both feet planted' in row.prompt
                assert 'At input time 4.000s' not in row.prompt
    finally:
        await service.close();await generation.close()


@pytest.mark.anyio
async def test_batch_admits_all_segments_before_launch_and_replays(project,tmp_path,monkeypatch):
    service,generation,provider,doc,cid=setup(project,tmp_path)
    source=tmp_path/'shots.mp4';scene_colors(source)
    ref=service.stage(doc.projectId,doc,source,uuid4())
    segments=[dict(id=str(uuid4()),start=i*.5,end=(i+1)*.5) for i in range(3)]
    session=project[2]
    doc=service.save(doc,{**doc.data.model_dump(),'source':ref,'duration':1.5,'fps':30,'segments':segments},session=session)
    segment_ids=[s['id'] for s in segments]
    launched=[]
    def launch(pid,eid,run_id):
        assert {str(row.segmentId) for row in service.get(pid,eid).data.runs}==set(segment_ids)
        launched.append(run_id)
        service.update_run(pid,eid,run_id,status='analyzing')
    monkeypatch.setattr(service,'launch',launch)
    try:
        for index, segment_id in enumerate(segment_ids):
            if index==2:
                request=dict(action='generateBatch',operationId=str(uuid4()),revision=doc.revision,segmentIds=segment_ids)
                with pytest.raises(ProjectError,match='框选'):
                    await service.action(doc.projectId,doc.id,request,session)
                assert not launched and not service.get(doc.projectId,doc.id).data.runs
            doc=await service.action(doc.projectId,doc.id,dict(action='anchor',operationId=str(uuid4()),
                revision=doc.revision,segmentId=segment_id,characterId=str(cid),time=index*.5+.2,
                box=dict(x=.1,y=.1,width=.5,height=.8)),session)
        request=dict(action='generateBatch',operationId=str(uuid4()),revision=doc.revision,segmentIds=segment_ids)
        accepted=await service.action(doc.projectId,doc.id,request,session)
        assert [str(row.segmentId) for row in accepted.data.runs]==segment_ids
        assert accepted.revision==doc.revision+1
        assert len({row.requestFingerprint for row in accepted.data.runs})==1
        replay=await service.action(doc.projectId,doc.id,request,session)
        assert [row.id for row in replay.data.runs]==launched
        assert all(row.status=='analyzing' for row in replay.data.runs)
        assert not provider.calls
    finally:
        await service.close();await generation.close()


@pytest.mark.anyio
async def test_video_submit_timeout_can_be_replaced_only_with_acknowledged_run(project,tmp_path,monkeypatch):
    from opendirector.integrations.generation_errors import transport_failure
    from opendirector.integrations.model_adapters import OpenAIChat
    service,generation,provider,doc,cid=setup(project,tmp_path)
    pid,eid=doc.projectId,doc.id
    started,release=asyncio.Event(),asyncio.Event()
    provider_generate=provider.generate

    async def chat(self,config,request):
        if response := writer_response(request):
            return response
        mappings=json.loads(request.messages[0]['content'][0]['text'].split('User mapping: ')[1].split('. Internal scene cuts:')[0])
        return json.dumps(dict(objects=[dict(sourceObjectId=m['sourceObjectId'],targetCharacterId=m['targetCharacterId'],
            anchorIds=[a['id'] for a in m['anchors']],sourceDescription='A person in a blue shirt',
            targetDescription='A person in a white shirt',temporalObservations=[]) for m in mappings],
            preservationRules=[],unresolvedIssues=[]))

    async def submit(config,task,submitted,**kwargs):
        if not provider.calls:
            provider.calls.append(task)
            started.set()
            await release.wait()
            raise transport_failure('submit', timeout=True)
        return await provider_generate(config,task,submitted,**kwargs)

    def request(action, **fields):
        return dict(action=action,operationId=str(uuid4()),revision=service.get(pid,eid).revision,**fields)

    async def act(value):
        return await service.action(pid,eid,value,project[2])

    monkeypatch.setattr(OpenAIChat,'chat',chat)
    monkeypatch.setattr(provider,'generate',submit)
    try:
        detected=await act(request('detect'))
        sid=str(detected.data.segments[0].id)
        await act(request('anchor',segmentId=sid,characterId=str(cid),time=.2,
                          box=dict(x=.1,y=.1,width=.5,height=.8)))
        initial=await act(request('generate',segmentId=sid,useKeyframePreviews=False))
        rid=str(initial.data.runs[-1].id)
        await asyncio.wait_for(started.wait(),30)
        with pytest.raises(ProjectError) as running:
            await act(request('generate',segmentId=sid,useKeyframePreviews=False))
        assert running.value.code=='workshop_active'
        release.set()
        await asyncio.wait_for(asyncio.gather(*list(service.workers.values())),30)
        failed=service.get(pid,eid).data.runs[-1]
        old_job=generation.get_job(pid,failed.jobId)
        assert (failed.status,failed.error)==('failed','workshop_submission_unknown')
        assert old_job.recovery=='review' and not old_job.externalTaskId
        with pytest.raises(ProjectError) as resume:
            await act(request('resume',runId=rid))
        assert resume.value.code=='workshop_submission_unknown'
        for run_ids in ([],[str(uuid4())]):
            with pytest.raises(ProjectError) as retry:
                await act(request('generate',segmentId=sid,useKeyframePreviews=False,runIds=run_ids))
            assert retry.value.code=='workshop_submission_unknown' and retry.value.details=={'runIds':[rid]}
        assert len(provider.calls)==1
        confirmed=request('generate',segmentId=sid,useKeyframePreviews=False,runIds=[rid])
        accepted=await act(confirmed)
        assert [str(row.id) for row in accepted.data.runs]==[confirmed['operationId']]
        await asyncio.wait_for(asyncio.gather(*list(service.workers.values())),30)
        ready=await act(confirmed)
        assert ready.data.runs[-1].status=='succeeded'
        assert ready.data.runs[-1].jobId!=old_job.id
        assert generation.get_job(pid,old_job.id).recovery=='review'
        assert len(provider.calls)==2
    finally:
        release.set()
        await service.close();await generation.close()


@pytest.mark.anyio
async def test_settings_patch_preserves_existing_workshop_and_replays(project,tmp_path):
    service,generation,_,doc,_=setup(project,tmp_path)
    try:
        change=dict(action='settings', operationId=str(uuid4()), revision=doc.revision,
                    settings={'analysisModelId':None, 'resolution':'480P'})
        result=await service.action(doc.projectId,doc.id,change,project[2])
        assert result.revision==doc.revision+1 and result.data.analysisModelId is None
        assert result.data.resolution=='480P'
        assert result.data.operations[change['operationId']]
        assert result.data.model_dump(exclude={'operations','analysisModelId','resolution'}) == doc.data.model_dump(exclude={'operations','analysisModelId','resolution'})
        assert await service.action(doc.projectId,doc.id,change,project[2])==result
        with pytest.raises(ProjectError) as conflict:
            await service.action(doc.projectId,doc.id,{**change,'operationId':str(uuid4())},project[2])
        assert conflict.value.code=='workshop_conflict'
    finally:
        await service.close();await generation.close()


@pytest.mark.anyio
async def test_conflicts_locks_and_unsupported_model_are_preflight(project,tmp_path):
    service,generation,provider,doc,cid=setup(project,tmp_path)
    try:
        with pytest.raises(ProjectError,match='修改'):
            await service.action(doc.projectId,doc.id,dict(action='detect',operationId=str(uuid4()),revision=doc.revision-1),project[2])
        doc=await service.action(doc.projectId,doc.id,dict(action='detect',operationId=str(uuid4()),revision=doc.revision),project[2])
        with pytest.raises(ProjectError,match='框选'):
            service.plan(doc.data,doc.data.segments[0])
        assert not provider.calls
    finally:
        await service.close();await generation.close()


@pytest.mark.anyio
@pytest.mark.parametrize('seconds',[.49,.5])
async def test_actual_frame_duration_controls_both_entrypoints(project,tmp_path,seconds):
    service,generation,provider,doc,cid=setup(project,tmp_path)
    path=tmp_path/'boundary.mp4'
    media.ffmpeg('-f','lavfi','-i','color=blue:s=64x64:r=100','-t',seconds,'-c:v','libx264','-pix_fmt','yuv420p',path)
    source=service.stage(doc.projectId,doc,path,uuid4())
    doc=service.save(doc,{**doc.data.model_dump(),'source':source,'duration':0,'segments':[]})
    try:
        async def action(name,**extra):
            d=service.get(doc.projectId,doc.id)
            return await service.action(doc.projectId,doc.id,dict(action=name,operationId=str(uuid4()),revision=d.revision,**extra),project[2])
        if seconds<.5:
            for name,extra in [('detect',{}),('generate',{'segmentId':str(uuid4())})]:
                with pytest.raises(ProjectError) as failure:
                    await action(name,**extra)
                assert failure.value.code=='workshop_short'
        else:
            doc=await action('detect')
            assert doc.data.duration==.5 and len(doc.data.segments)==1
            doc=await action('anchor',segmentId=str(doc.data.segments[0].id),characterId=str(cid),time=.1,box=dict(x=.1,y=.1,width=.5,height=.5))
            assert service.plan(doc.data,doc.data.segments[0])[1]==4
        assert not provider.calls
    finally:
        await service.close();await generation.close()


@pytest.mark.anyio
async def test_agent_service_shares_revisions_and_locks(project,tmp_path):
    from opendirector.agent.tools import AgentTools
    service,generation,provider,doc,cid=setup(project,tmp_path)
    generation.character_workshop=service
    agent=AgentTools(service.projects,generation,generation.configs)
    async def call(value):
        return await agent.execute(doc.projectId,uuid4(),project[2],str(uuid4()),'workshop',dict(editorId=str(doc.id),request=value),[],None,'codex')
    try:
        request=dict(action='detect',operationId=str(uuid4()),revision=doc.revision)
        value=await call(request)
        assert value==service.get(doc.projectId,doc.id).model_dump(mode='json')
        assert await call(request)==value
        current=service.get(doc.projectId,doc.id)
        node=service.projects.snapshot(doc.projectId).canvasItems[0]
        assert send(service.projects,doc.projectId,'canvas.update',session=project[2],versions=[ver('canvas_item',node)],itemId=node.id,locked=True).status=='applied'
        with pytest.raises(ProjectError):
            await call(dict(action='save',operationId=str(uuid4()),revision=current.revision,data={**current.data.model_dump(mode='json'),'rules':'changed'}))
        assert not provider.calls
    finally:
        await service.close();await generation.close()


def test_h3_prompt_has_explicit_target_source_mappings_and_converted_times():
    from opendirector.integrations.character_replacement_prompt import compile_prompt
    mappings=[dict(sourceObjectId='A',label='A',targetImageNumbers=[2],anchors=[dict(inputTime=1)]),
              dict(sourceObjectId='B',label='B',targetImageNumbers=[1,3],anchors=[dict(inputTime=2)])]
    objects=[dict(sourceObjectId='A',targetCharacterId='targetA',sourceDescription='Blue suit',targetDescription='Red-haired person',openingView='Back of head and shoulders',temporalObservations=[dict(time=10.4,description='Turns toward camera')]),
             dict(sourceObjectId='B',targetCharacterId='targetB',sourceDescription='White suit',targetDescription='Black-haired person',openingView=None,temporalObservations=[],endingObservations=['双脚始终着地。'])]
    prompt=compile_prompt(objects,mappings,start=10,end=10.8,seconds=4,h3=True)
    assert 'replace <Subject 3> with <Subject 1>' in prompt
    assert 'replace <Subject 4> with <Subject 2>' in prompt
    assert '<Picture 2>: Red-haired person' in prompt
    assert '<Picture 1> and <Picture 3>: Black-haired person' in prompt
    assert 'At input time 2.000s' in prompt
    summary=prompt.split('summary:\n',1)[1].split('retention_analysis:',1)[0]
    assert 'From frame zero, <Subject 1>' in summary and 'Back of head and shoulders' in summary
    assert 'From frame zero, <Subject 2>' not in summary
    edited=compile_prompt(objects,mappings,start=10,end=10.8,seconds=4,h3=True,language='zh',rules='人物始终看向镜头')
    assert '<Video 1> 片尾，<Subject 2> 在可见时遵循原片观察：双脚始终着地。' in edited
    summary=edited.split('summary:\n',1)[1].split('retention_analysis:',1)[0]
    assert '用户明确要求的改动：人物始终看向镜头' in summary
    assert '原片首帧中，<Subject 3>' in summary and '从首帧起，<Subject 1> 沿用' not in summary
    assert all(section+':' in prompt for section in ['subject_definitions','summary','retention_analysis','detailed_description','overall_soundscape','non_diegetic_music'])


@pytest.mark.parametrize(('scope','language','h3','frame','instruction','boundary','contradiction'), [
    ('face','zh',True,False,'仅用 <Subject 1> 的脸部替换 <Subject 2> 的脸部','保留原发型、发际线、耳朵和头部外轮廓','不要将原人物的脸、头发和衣服转移'),
    ('head','zh',False,True,'仅用 <Subject 1> 的头部替换 <Subject 2> 的头部','只替换选中人物脖子以上的头部','保持参考图中的脸、发型、体型与服装'),
    ('face','en',False,True,'replace only the face of <Subject 2>','Preserve the original hair, hairline, ears and outer head silhouette','Keep the target face, hair, physique and clothing'),
    ('head','en',False,False,'replace only the head of <Subject 2>','Preserve the original neck, body, clothing','Do not transfer the source face, hair or clothing'),
])
def test_partial_replacement_preserves_source_appearance_outside_the_region(scope,language,h3,frame,instruction,boundary,contradiction):
    from opendirector.integrations.character_replacement_prompt import compile_prompt
    mappings=[dict(sourceObjectId='A',label='A',targetImageNumbers=[2],anchors=[dict(inputTime=0)])]
    objects=[dict(sourceObjectId='A',targetCharacterId='B',sourceDescription='Source',targetDescription='Target')]
    prompt=compile_prompt(objects,mappings,start=0,end=1,seconds=4,h3=h3,frame=frame,language=language,scope=scope)
    assert instruction in prompt and boundary in prompt and contradiction not in prompt
    if frame:
        assert '<Video 1>' not in prompt


@pytest.mark.anyio
async def test_optional_middle_frame_uses_image_references_without_becoming_first_frame(project,tmp_path,monkeypatch):
    service,generation,provider,doc,cid=setup(project,tmp_path)
    image=generation.configs.save('image','http://127.0.0.1:12345/v1','MiniMax-H3-Image','',connection_type='self_hosted',protocol='openai',auth_mode='none')
    from opendirector.domain.image_output import keyframe_image_parameters, resolve_image_output
    from opendirector.domain.input_rules import input_rules
    config = generation.configs.resolve(image['id'], 'image')
    rules = input_rules(config)
    parameters = keyframe_image_parameters(config, rules, 720, 1270)
    assert resolve_image_output(config, rules, parameters) == '720x1270'
    doc=service.save(doc,{**doc.data.model_dump(),'imageModelId':image['id'],'replacementScope':'head'})
    async def action(name,**extra):
        d=service.get(doc.projectId,doc.id)
        return await service.action(doc.projectId,doc.id,dict(action=name,operationId=str(uuid4()),revision=d.revision,**extra),project[2])
    from opendirector.integrations.model_adapters import OpenAIChat
    analysis_requests=[]
    async def chat(self,config,request):
        if response := writer_response(request):
            return response
        instruction=request.messages[0]['content'][0]['text']
        analysis_requests.append(instruction)
        mapping=json.loads(instruction.split('User mapping: ')[1].split('. Internal scene cuts:')[0])[0]
        observations = ([dict(time=0, description='Looks into the camera')]
                        if 'same marked keyframe' in instruction else [])
        draft_input = next((part['text'] for part in request.messages[0]['content'] if part.get('text', '').startswith('User video prompt draft:')), '')
        assert 'is a replacement-frame preview' not in draft_input
        return json.dumps(dict(objects=[dict(sourceObjectId=mapping['sourceObjectId'],targetCharacterId=mapping['targetCharacterId'],anchorIds=[a['id'] for a in mapping['anchors']],sourceDescription='Blue shirt',targetDescription='Broad face',temporalObservations=observations)],unresolvedIssues=[],draftEdits='Add a mole on the right cheek.' if draft_input else ''))
    monkeypatch.setattr(OpenAIChat,'chat',chat)
    try:
        doc=await action('detect');sid=str(doc.data.segments[0].id)
        marked=await action('anchor',segmentId=sid,characterId=str(cid),time=.4,box=dict(x=.1,y=.1,width=.5,height=.5))
        binding=marked.data.segments[0].bindings[0]
        await action('anchor',segmentId=sid,bindingId=str(binding.id),characterId=str(cid),time=.6,box=dict(x=.2,y=.1,width=.5,height=.5))
        await action('frame',segmentId=sid,anchorId=str(binding.anchors[0].id),time=.6)
        await asyncio.wait_for(asyncio.gather(*list(service.workers.values())),30)
        row=service.get(doc.projectId,doc.id).data.runs[-1]
        assert row.status=='succeeded' and row.result.kind=='image'
        assert row.previewTime==.4 and len(provider.calls)==1
        assert row.previewAnchorId==binding.anchors[0].id
        assert row.segment.bindings[0].anchors==binding.anchors
        assert 'All source images show the same marked keyframe' in analysis_requests[-1]
        assert 'temporalObservations:[]' in analysis_requests[-1]
        assert 'temporalObservations:[{time:' not in analysis_requests[-1]
        assert json.loads(row.analysis)['objects'][0]['temporalObservations'] == []
        assert row.analysisFrames == ()
        assert '<Picture 1>' in row.prompt and '<Video 1>' not in row.prompt
        assert row.prepared.fingerprint==binding.anchors[0].frame.fingerprint
        job=generation.get_job(doc.projectId,row.jobId)
        assert job.inputSnapshot.spec.kind=='image'
        assert row.replacementScope=='head' and 'head above the neck' in job.inputSnapshot.spec.prompt
        assert 'only the head above the neck' in analysis_requests[-1]
        assert [r.asset.kind for r in job.inputSnapshot.references]==['image','image','image']
        assert job.adapterParameters['size'] == '1920x1080'
        assert '<Picture 2> is a selection diagram' in row.prompt
        assert job.inputSnapshot.references[1].name == 'keyframe-locator.png'
        meta = service.assets.get(doc.projectId, row.result.assetId).metadata
        assert (meta.width, meta.height) == (160, 96)
        with pytest.raises(ProjectError) as wrong_geometry:
            service.keyframe_result(doc, row, row.raw, '1024x1536', tmp_path)
        assert wrong_geometry.value.code == 'workshop_image_geometry'
        assert '<Picture 3>' in row.prompt
        assert all(r.role=='reference' for r in job.inputSnapshot.references)
        assert not service.get(doc.projectId,doc.id).data.segments[0].adoptedRunId
        published=await action('publishPreview',runId=str(row.id))
        assert published.data.publishedPreviews==(row.result,)
        edge=next(c for c in published.inputConnections if c.asset==row.result)
        snapshot=service.projects.snapshot(doc.projectId)
        assert any(i.id==edge.sourceId and i.kind=='image' and i.binding.objectRef==row.result for i in snapshot.canvasItems)
        repeated=await action('publishPreview',runId=str(row.id))
        assert repeated.revision==published.revision
        await action('generate',segmentId=sid,runId=str(row.id))
        doc=service.get(doc.projectId,doc.id)
        accepted=doc.data.runs[-1]
        assert accepted.frameReferenceRunId==row.id
        assert accepted.combinedPreview and accepted.candidateNumber == row.candidateNumber
        assert next(r for r in doc.data.runs if r.id == row.id).candidateHidden
        # Changing next-generation intent must not change the accepted reference.
        doc=service.save(doc,{**doc.data.model_dump(),'replacementScope':'face'},session=project[2])
        assert service.frame_reference(doc.data,doc.data.segments[0]) is None
        await asyncio.wait_for(asyncio.gather(*list(service.workers.values())),30)
        video=service.get(doc.projectId,doc.id).data.runs[-1]
        assert video.status=='succeeded' and video.frameReferenceRunId==row.id
        assert video.replacementScope=='head'
        job=generation.get_job(doc.projectId,video.jobId)
        assert [r.asset.kind for r in job.inputSnapshot.references]==['video','image','image']
        assert job.inputSnapshot.references[-1].asset==row.result
        assert all(r.role=='reference' for r in job.inputSnapshot.references)
        assert '<Picture 2> is a replacement-frame preview at input time 2.000s' in video.prompt
        assert 'not a first-frame constraint' in video.prompt
        assert 'head above the neck' in job.inputSnapshot.spec.prompt
        current=service.get(doc.projectId,doc.id)
        current=service.save(current,{**current.data.model_dump(),'replacementScope':'head'},session=project[2])
        later=current.data.segments[0].bindings[0].anchors[-1]
        await action('frame',segmentId=sid,anchorId=str(later.id))
        await asyncio.wait_for(asyncio.gather(*list(service.workers.values())),30)
        current=service.get(doc.projectId,doc.id)
        later_frame=current.data.runs[-1]
        assert later_frame.status=='succeeded'
        draft='Add a mole on the right cheek.'
        service.save(current,{**current.data.model_dump(),'segments':[
            {**s.model_dump(),'promptOverride':video.prompt+'\n'+draft} for s in current.data.segments
        ]},session=project[2])
        calls_before_batch=len(analysis_requests)
        await action('generateBatch',segmentIds=[sid])
        await asyncio.wait_for(asyncio.gather(*list(service.workers.values())),30)
        current=service.get(doc.projectId,doc.id)
        batch=current.data.runs[-1]
        assert batch.status=='succeeded' and batch.frameReferenceRunId==later_frame.id
        assert len(analysis_requests)==calls_before_batch+1 and batch.analysisCacheRunId is None
        batch_job=generation.get_job(doc.projectId,batch.jobId)
        assert batch_job.inputSnapshot.references[-1].asset==later_frame.result
        assert '<Picture 2> is a replacement-frame preview at input time 3.000s' in batch_job.inputSnapshot.spec.prompt
        assert batch_job.inputSnapshot.spec.prompt.count('is a replacement-frame preview')==1
        assert draft in batch_job.inputSnapshot.spec.prompt
        current=service.save(current,{**current.data.model_dump(),'replacementScope':'face'},session=project[2])
        draft='Add a mole on the right cheek.'
        service.save(current,{**current.data.model_dump(),'segments':[
            {**s.model_dump(),'promptOverride':video.prompt+'\n'+draft} if str(s.id)==sid else s.model_dump() for s in current.data.segments
        ]},session=project[2])
        await action('generate',segmentId=sid)
        await asyncio.wait_for(asyncio.gather(*list(service.workers.values())),30)
        face=service.get(doc.projectId,doc.id).data.runs[-1]
        assert face.status=='succeeded' and face.replacementScope=='face' and face.frameReferenceRunId is None
        job=generation.get_job(doc.projectId,face.jobId)
        assert [r.asset.kind for r in job.inputSnapshot.references]==['video','image']
        assert 'Preserve the original hair, hairline, ears' in job.inputSnapshot.spec.prompt
        assert draft in job.inputSnapshot.spec.prompt
        assert 'is a replacement-frame preview' not in job.inputSnapshot.spec.prompt
        assert 'only facial features and skin inside the face' in analysis_requests[-1]
        from opendirector.domain.generation import GenerationError, GenerationFailure
        monkeypatch.setattr(provider,'generate',AsyncMock(side_effect=GenerationError(GenerationFailure(
            category='reference', stage='submit', message='Input declined', suggestion='Check inputs',
            providerCode='InputImageSensitiveContentDetected', httpStatus=400,
        ))))
        await action('frame',segmentId=sid,anchorId=str(binding.anchors[0].id))
        await asyncio.wait_for(asyncio.gather(*list(service.workers.values())),30)
        blocked=service.get(doc.projectId,doc.id).data.runs[-1]
        assert blocked.status=='failed' and blocked.error=='workshop_image_moderation'
        with pytest.raises(ProjectError) as failure:
            await action('resume',runId=str(blocked.id))
        assert failure.value.code=='workshop_image_moderation'
    finally:
        await service.close();await generation.close()


@pytest.mark.anyio
async def test_track_history_restores_both_tracks_and_retains_operation_receipts(project,tmp_path):
    service,generation,provider,doc,cid=setup(project,tmp_path)
    try:
        source=tmp_path/'longer.mp4';fixture_media(source,1.6)
        ref=service.stage(doc.projectId,doc,source,uuid4())
        doc=service.save(doc,{**doc.data.model_dump(),'source':ref},session=project[2])
        doc=await service.action(doc.projectId,doc.id,dict(action='detect',operationId=str(uuid4()),revision=doc.revision),project[2])
        before=doc.data.segments
        operation=dict(action='split',operationId=str(uuid4()),revision=doc.revision,segmentId=str(before[0].id),time=.8)
        doc=await service.action(doc.projectId,doc.id,operation,project[2])
        split=doc.data.segments
        assert len(split)==2
        def step(name):
            current=service.get(doc.projectId,doc.id)
            receipt=send(service.projects,doc.projectId,name,session=project[2],versions=[ver('editor_document',current)],targetCommandId=operation['operationId'])
            assert receipt.status=='applied',receipt
            return service.get(doc.projectId,doc.id)
        doc=step('history.undo')
        assert doc.data.segments==before and operation['operationId'] in doc.data.operations
        assert await service.action(doc.projectId,doc.id,operation,project[2])==doc
        doc=step('history.redo')
        assert doc.data.segments==split and not provider.calls
        doc=step('history.undo')
        assert doc.data.segments==before
        # A later field change is preserved by nested history replay.
        newer={**operation,'operationId':str(uuid4()),'revision':doc.revision}
        doc=await service.action(doc.projectId,doc.id,newer,project[2])
        doc=service.save(doc,{**doc.data.model_dump(),'rules':'Independent text edit'},session=project[2])
        receipt=send(service.projects,doc.projectId,'history.undo',session=project[2],versions=[ver('editor_document',doc)],targetCommandId=newer['operationId'])
        assert receipt.status=='applied',receipt
        doc=service.get(doc.projectId,doc.id)
        assert doc.data.rules=='Independent text edit' and doc.data.segments==before
    finally:
        await service.close();await generation.close()


@pytest.mark.anyio
async def test_supplement_anchor_commits_its_selected_material_atomically(project,tmp_path):
    service,generation,provider,doc,cid=setup(project,tmp_path)
    async def action(name,**extra):
        current=service.get(doc.projectId,doc.id)
        return await service.action(doc.projectId,doc.id,dict(action=name,operationId=str(uuid4()),revision=current.revision,**extra),project[2])
    try:
        doc=await action('detect');sid=str(doc.data.segments[0].id)
        doc=await action('anchor',segmentId=sid,characterId=str(cid),time=.1,box=dict(x=.1,y=.1,width=.5,height=.8))
        binding=doc.data.segments[0].bindings[0]
        alternate=doc.data.characters[0].model_copy(update={'id':uuid4(),'name':'Alternate appearance'})
        doc=service.save(doc,{**doc.data.model_dump(),'characters':(*doc.data.characters,alternate)},session=project[2])
        doc=await action('anchor',segmentId=sid,bindingId=str(binding.id),characterId=str(alternate.id),time=.4,box=dict(x=.2,y=.2,width=.4,height=.7))
        assert len(doc.data.segments[0].bindings)==1
        updated=doc.data.segments[0].bindings[0]
        assert updated.id==binding.id and updated.characterId==alternate.id
        assert len(updated.anchors)==2 and updated.anchors[0]==binding.anchors[0]
        assert not provider.calls
    finally:
        await service.close();await generation.close()


@pytest.mark.anyio
@pytest.mark.parametrize('phase',['analysis','submitted','admission'])
async def test_cancel_workshop_attempt_before_and_after_provider_submission(project,tmp_path,monkeypatch,phase):
    service,generation,provider,doc,cid=setup(project,tmp_path)
    during_analysis=phase=='analysis'
    entered=asyncio.Event()
    gate=asyncio.Event()
    import threading
    release=threading.Event()
    if phase=='admission':
        original=generation.prepare
        loop=asyncio.get_running_loop()
        def prepare(*args,**kwargs):
            loop.call_soon_threadsafe(entered.set)
            assert release.wait(15)
            return original(*args,**kwargs)
        monkeypatch.setattr(generation,'prepare',prepare)
    cancelled=[]
    from opendirector.integrations.model_adapters import OpenAIChat
    async def chat(self,config,request):
        if response := writer_response(request):
            return response
        if during_analysis:
            entered.set();await gate.wait()
        m=json.loads(request.messages[0]['content'][0]['text'].split('User mapping: ')[1].split('. Internal scene cuts:')[0])[0]
        return json.dumps(dict(objects=[dict(sourceObjectId=m['sourceObjectId'],targetCharacterId=m['targetCharacterId'],anchorIds=[a['id'] for a in m['anchors']],sourceDescription='Blue shirt',targetDescription='Green shirt',temporalObservations=[])],unresolvedIssues=[]))
    monkeypatch.setattr(OpenAIChat,'chat',chat)
    async def generate(config,task,submitted,**kwargs):
        provider.calls.append(task);await submitted('cancel-fixture');entered.set();await gate.wait()
        return 'mp4',provider.content
    async def cancel(config,external): cancelled.append(external)
    monkeypatch.setattr(provider,'generate',generate)
    monkeypatch.setattr(provider,'cancel',cancel,raising=False)
    async def action(name,**extra):
        d=service.get(doc.projectId,doc.id)
        return await service.action(doc.projectId,doc.id,dict(action=name,operationId=str(uuid4()),revision=d.revision,**extra),project[2])
    try:
        doc=await action('detect');sid=str(doc.data.segments[0].id)
        await action('anchor',segmentId=sid,characterId=str(cid),time=.1,box=dict(x=.1,y=.1,width=.5,height=.5))
        doc=await action('generate',segmentId=sid);rid=doc.data.runs[-1].id
        await asyncio.wait_for(entered.wait(),20)
        request=dict(action='cancel',operationId=str(uuid4()),revision=1,runIds=[str(rid)])
        pending=asyncio.create_task(service.action(doc.projectId,doc.id,request,project[2]))
        if phase=='admission':
            await asyncio.sleep(.05)
            assert not pending.done()
            release.set()
        doc=await pending
        assert doc.data.runs[-1].status=='cancelled' and not doc.data.runs[-1].result
        assert len(provider.calls)<=1
        if phase!='admission': assert len(provider.calls)==(0 if during_analysis else 1)
        if not during_analysis:
            assert generation.get_job(doc.projectId,doc.data.runs[-1].jobId).status=='cancelled'
            if phase=='submitted': assert cancelled==['cancel-fixture']
        assert await service.action(doc.projectId,doc.id,request,project[2])==doc
        assert not service.workers
    finally:
        release.set();gate.set();await service.close();await generation.close()


@pytest.mark.anyio
async def test_prompt_drafts_languages_and_separate_clip_publication(project,tmp_path,monkeypatch):
    service,generation,provider,doc,cid=setup(project,tmp_path)
    source=tmp_path/'two-tones.mp4'
    media.ffmpeg('-f','lavfi','-i','testsrc2=size=160x96:rate=25',
        '-f','lavfi','-i',r'aevalsrc=sin(2*PI*if(lt(t\,0.8)\,440\,880)*t):s=16000',
        '-t',2.4,'-c:v','libx264','-pix_fmt','yuv420p','-c:a','aac',source)
    ref=service.stage(doc.projectId,doc,source,uuid4())
    segments=[dict(id=uuid4(),start=i*.8,end=(i+1)*.8,intent='keep' if i==2 else 'replace') for i in range(3)]
    segments[0]['rules']='人物始终看向镜头'
    doc=service.save(doc,{**doc.data.model_dump(),'source':ref,'duration':2.4,'fps':25,'segments':segments,'promptLanguage':'zh','rules':'Legacy project-wide instruction'},session=project[2])
    async def action(name,**extra):
        current=service.get(doc.projectId,doc.id)
        return await service.action(doc.projectId,doc.id,dict(action=name,operationId=str(uuid4()),revision=current.revision,**extra),project[2],source='agent')
    requests=[]
    async def chat(self,config,request):
        if response := writer_response(request):
            return response
        text=request.messages[0]['content'][0]['text'];requests.append(text)
        mappings=json.loads(text.split('User mapping: ')[1].split('. Internal scene cuts:')[0])
        chinese='values in Chinese' in text
        draft_input = next((part['text'] for part in request.messages[0]['content'] if part.get('text', '').startswith('User video prompt draft:')), '')
        if draft_input:
            assert '保留原动作' in draft_input and 'Later draft' not in draft_input
        return json.dumps(dict(objects=[dict(sourceObjectId=m['sourceObjectId'],targetCharacterId=m['targetCharacterId'],anchorIds=[a['id'] for a in m['anchors']],
            sourceDescription='框内原人物' if chinese else 'Source person',targetDescription='白色背心、黑发' if chinese else 'Black hair and white tank top',temporalObservations=[]) for m in mappings],unresolvedIssues=[],draftEdits='保持原有动作' if draft_input else ''))
    from opendirector.integrations.model_adapters import OpenAIChat
    monkeypatch.setattr(OpenAIChat,'chat',chat)
    async def completed():
        await asyncio.wait_for(asyncio.gather(*list(service.workers.values())),30)
        value=service.get(doc.projectId,doc.id)
        assert value.data.runs[-1].status=='succeeded',value.data.runs[-1].error
        return value
    try:
        for s in segments[:2]:
            await action('anchor',segmentId=str(s['id']),characterId=str(cid),time=s['start']+.2,box=dict(x=.1,y=.1,width=.5,height=.8))
        await action('prompt',segmentId=str(segments[0]['id']))
        doc=await completed();prepared=doc.data.runs[-1]
        assert prepared.kind=='prompt' and prepared.promptLanguage=='zh'
        assert '用 <Subject 1> 替换 <Subject 2>' in prepared.prompt and '白色背心' in prepared.prompt
        assert prepared.rules=='人物始终看向镜头' and prepared.rules in prepared.prompt
        assert not prepared.jobId and not provider.calls and not service.projects.snapshot(doc.projectId).generationSpecs
        assert not doc.data.segments[0].promptOverride
        edited='按 <Video 1> 当前片段，以 <Picture 1> 替换人物，保留原动作。'
        red=tmp_path/'red.mp4';media.ffmpeg('-f','lavfi','-i','color=red:size=160x96:rate=25:duration=4','-c:v','libx264','-pix_fmt','yuv420p',red);provider.content=red.read_bytes()
        doc=service.save(doc,{**doc.data.model_dump(),'segments':[s.model_copy(update={'promptOverride':edited}) if i==0 else s for i,s in enumerate(doc.data.segments)]},session=project[2])
        await action('generate',segmentId=str(segments[0]['id']))
        accepted=service.get(doc.projectId,doc.id).data.runs[-1]
        doc=service.get(doc.projectId,doc.id)
        doc=service.save(doc,{**doc.data.model_dump(),'promptLanguage':'en','segments':[s.model_copy(update={'promptOverride':'Later draft'}) if i==0 else s for i,s in enumerate(doc.data.segments)]},session=project[2])
        doc=await completed();first=doc.data.runs[-1]
        assert first.id==accepted.id and first.segment.promptOverride==edited
        assert first.promptLanguage=='zh' and first.analysisCacheRunId is None
        spec=next(s for s in service.projects.snapshot(doc.projectId).generationSpecs if s.id==first.specId)
        assert spec.prompt==first.prompt and '保持原有动作' in spec.prompt and '白色背心' in spec.prompt
        blue=tmp_path/'blue.mp4';media.ffmpeg('-f','lavfi','-i','color=blue:size=160x96:rate=25:duration=4','-c:v','libx264','-pix_fmt','yuv420p',blue);provider.content=blue.read_bytes()
        await action('generate',segmentId=str(segments[1]['id']))
        doc=await completed();second=doc.data.runs[-1]
        assert second.promptLanguage=='en' and 'Black hair and white tank top' in second.prompt
        assert second.rules=='' and prepared.rules not in second.prompt and 'Legacy project-wide instruction' not in second.prompt
        assert 'Later draft' not in second.prompt and len(provider.calls)==2
        assert len(requests)==3
        # Place an older candidate while leaving the second segment unadopted.
        alternate=first.model_copy(update={'id':uuid4(),'result':second.result})
        doc=service.save(doc,{**doc.data.model_dump(),'runs':[*doc.data.runs,alternate]},session=project[2])
        doc=await action('selectCandidate',segmentId=str(segments[0]['id']),runId=str(first.id))
        assert doc.data.segments[0].selectedRunId==first.id
        assert not doc.data.segments[0].adoptedRunId
        before={i.id for i in service.projects.snapshot(doc.projectId).canvasItems}
        operation=dict(action='exportSegments',operationId=str(uuid4()),revision=doc.revision)
        doc=await service.action(doc.projectId,doc.id,operation,project[2])
        state=service.projects.snapshot(doc.projectId)
        outputs=[i for i in state.canvasItems if i.kind=='video' and i.id not in before]
        assert len(outputs)==3 and not doc.data.export
        assert outputs[0].position.y+outputs[0].height < outputs[1].position.y
        owner=next(i for i in state.canvasItems if i.kind=='character_workshop')
        from opendirector.media.probe import probe_file
        import subprocess,numpy as np
        for i,node in enumerate(outputs):
            asset=next(a for a in state.assets if a.id==node.binding.objectRef.assetId)
            assert asset.provenance.sourceItemId==owner.id
            assert node.title.startswith(owner.title)
            file=tmp_path/f'export-{i}.mp4';service.copy(doc.projectId,node.binding.objectRef,file)
            assert media.facts(file)['duration']==pytest.approx(.8,abs=.001)
            assert probe_file(file,'video')['hasAudio']
            pcm=subprocess.check_output(['ffmpeg','-v','error','-i',str(file),'-vn','-ac','1','-ar','16000','-f','f32le','-'])
            signal=np.frombuffer(pcm,dtype='<f4')[1600:10000]
            peak=np.fft.rfftfreq(len(signal),1/16000)[np.argmax(abs(np.fft.rfft(signal)))]
            assert peak==pytest.approx(440 if i==0 else 880,abs=5)
            if i<2:
                frame=tmp_path/f'candidate-{i}.png';media.frame(file,.4,frame)
                assert center_color(frame)==(0,2)[i]
            else:
                assert asset.provenance.sources==(doc.data.source,)
        assert await service.action(doc.projectId,doc.id,operation,project[2])==doc
        assert len([i for i in service.projects.snapshot(doc.projectId).canvasItems
                    if i.kind=='video' and i.id not in before])==3
        doc=await action('export')
        joined=tmp_path/'joined-edits.mp4';service.copy(doc.projectId,doc.data.export,joined)
        frame=tmp_path/'edited-frame.png'
        media.frame(joined,.4,frame);assert center_color(frame)==0
        media.frame(joined,1.2,frame);assert center_color(frame)==2
        other = [str(r.id) for r in doc.data.runs if r.segmentId == first.segmentId and r.kind != 'prompt' and r.id != first.id]
        with pytest.raises(ProjectError) as confirmation:
            await action('adopt',segmentId=str(segments[0]['id']),runId=str(first.id))
        assert confirmation.value.code == 'workshop_discard_confirmation'
        doc=await action('adopt',segmentId=str(segments[0]['id']),runId=str(first.id),discardRunIds=other)
        assert [r.id for r in doc.data.runs if r.segmentId == first.segmentId and r.kind != 'prompt' and not r.candidateHidden] == [first.id]
        doc=await action('adopt',segmentId=str(segments[1]['id']),runId=str(second.id))
        history=doc.data.runs
        doc=await action('merge',segmentIds=[str(segments[0]['id']),str(segments[1]['id'])])
        assert len(doc.data.segments)==2 and len(doc.data.segments[0].resultClips)==2
        assert doc.data.segments[0].end==pytest.approx(1.6) and doc.data.runs==history
        with pytest.raises(ProjectError):
            await action('adopt',segmentId=str(doc.data.segments[0].id),runId=str(first.id))
        doc=await action('export')
        joined=tmp_path/'joined-edits.mp4';service.copy(doc.projectId,doc.data.export,joined)
        frame=tmp_path/'edited-frame.png'
        media.frame(joined,.4,frame);assert center_color(frame)==0
        media.frame(joined,1.2,frame);assert center_color(frame)==2
        sid=str(doc.data.segments[0].id)
        with pytest.raises(ProjectError) as too_short:
            await action('split',segmentId=sid,time=.4)
        assert too_short.value.code=='workshop_edit_range'
        doc=await action('split',segmentId=sid,time=.8)
        assert len(doc.data.segments)==3
        assert str(doc.data.segments[0].resultClips[0].runId)==str(first.id)
        assert str(doc.data.segments[1].resultClips[0].runId)==str(second.id)
        with pytest.raises(ProjectError) as confirmation:
            await action('keep',segmentIds=[sid])
        assert confirmation.value.code=='workshop_replace_confirmation'
        assert service.get(doc.projectId,doc.id).data.segments[0].resultClips
        doc=await action('keep',segmentIds=[sid],replaceConfirmed=True)
        assert doc.data.segments[0].intent=='keep' and doc.data.segments[0].resultClips is None
        doc=await action('deleteResult',segmentIds=[sid])
        assert doc.data.segments[0].intent=='replace' and doc.data.segments[0].resultClips==()
        doc=await action('export')
        assert doc.data.export
        forged=doc.data.model_dump(mode='json')
        forged['segments'][0]['resultClips']=[dict(start=0,end=.8,runId=str(first.id))]
        with pytest.raises(ProjectError) as restricted: await action('save',data=forged)
        assert restricted.value.code=='workshop_conflict'
        doc=await action('merge',segmentIds=[sid,str(doc.data.segments[1].id)])
        assert doc.data.segments[0].resultClips[0].start==pytest.approx(.8)
        doc=await action('export')
        gap_fill=tmp_path/'joined-with-gap.mp4';service.copy(doc.projectId,doc.data.export,gap_fill)
        media.frame(gap_fill,1.2,frame);assert center_color(frame)==2
        from PIL import Image
        source_frame=tmp_path/'source-frame.png';media.frame(source,.4,source_frame)
        media.frame(gap_fill,.4,frame)
        source_image=Image.open(source_frame).convert('RGB')
        result_image=Image.open(frame).convert('RGB')
        expected=source_image.getpixel((source_image.width//2,source_image.height//2))
        actual=result_image.getpixel((result_image.width//2,result_image.height//2))
        assert actual==pytest.approx(expected,abs=12)
        doc=await action('split',segmentId=sid,time=.8)
        assert doc.data.segments[0].resultClips==() and doc.data.segments[1].resultClips[0].runId==second.id
        doc=await action('keep',segmentIds=[sid])
        with pytest.raises(ProjectError): await action('merge',segmentIds=[sid,str(doc.data.segments[2].id)])
        assert doc.data.runs==history and len(provider.calls)==2
        # Omitted extension defaults preserve retained historical command JSON.
        from opendirector.domain.creation.character_workshop import WorkshopSegment,CharacterWorkshopData
        assert 'promptOverride' not in WorkshopSegment(id=uuid4(),start=0,end=1).model_dump(mode='json')
        assert 'selectedRunId' not in WorkshopSegment(id=uuid4(),start=0,end=1).model_dump(mode='json')
        assert 'promptLanguage' not in CharacterWorkshopData().model_dump(mode='json')
    finally:
        await service.close();await generation.close()

@pytest.mark.anyio
async def test_export_to_timeline_preserves_segment_split(project,tmp_path,monkeypatch):
    service,generation,provider,doc,cid=setup(project,tmp_path)
    pid=doc.projectId
    source=tmp_path/'cuts.mp4'
    media.ffmpeg('-f','lavfi','-i','testsrc2=size=160x96:rate=25','-f','lavfi','-i','sine=frequency=440:sample_rate=48000',
        '-t',1.6,'-c:v','libx264','-pix_fmt','yuv420p','-c:a','aac',source)
    ref=service.stage(pid,doc,source,uuid4())
    segments=[dict(id=uuid4(),start=0,end=.8,intent='keep'),dict(id=uuid4(),start=.8,end=1.6,intent='keep')]
    doc=service.save(doc,{**doc.data.model_dump(),'source':ref,'duration':1.6,'fps':25,'width':160,'height':96,'segments':segments},session=project[2])
    before={i.id for i in service.projects.snapshot(pid).canvasItems}
    # Composition itself is covered by the export tests; here the timeline
    # document, node and connection are what matter.
    import shutil as _shutil
    monkeypatch.setattr(CharacterWorkshop,'output_pieces',lambda self,doc,segment,source,folder:(
        [(segment.start,segment.end,source,True)],[doc.data.source]))
    monkeypatch.setattr(media,'compose',lambda source,pieces,fps,width,height,output,folder:_shutil.copyfile(source,output))
    doc=await service.action(pid,doc.id,dict(action='exportTimeline',operationId=str(uuid4()),revision=doc.revision),project[2])
    state=service.projects.snapshot(pid)
    nodes=[i for i in state.canvasItems if i.id not in before]
    assert len(nodes)==1 and nodes[0].kind=='timeline',nodes
    node=nodes[0]
    owner=next(i for i in state.canvasItems if i.kind=='character_workshop')
    assert node.position.x>owner.position.x+owner.width
    assert node.binding.role=='editor' and node.binding.objectRef.id is not None
    timeline=next(d for d in state.editorDocuments if d.id==node.binding.objectRef.id)
    assert timeline.kind=='timeline'
    track=timeline.data.tracks[0]
    assert track.kind=='visual' and len(track.clips)==2
    assert all(abs(clip.outPoint-.8)<.05 for clip in track.clips)
    assert timeline.data.fps==25 and timeline.data.width==160 and timeline.data.height==96
    # The workshop node is the source of the timeline's first clip, which is
    # what the canvas draws as the edge between the two nodes.
    assert len(timeline.inputConnections)==1
    assert timeline.inputConnections[0].sourceId==owner.id
    assert timeline.inputConnections[0].slotId==track.clips[0].id
    assert timeline.inputConnections[0].asset==track.clips[0].resource.asset
    # Exporting again refreshes that timeline instead of piling up nodes.
    doc=await service.action(pid,doc.id,dict(action='exportTimeline',operationId=str(uuid4()),revision=doc.revision),project[2])
    after=service.projects.snapshot(pid)
    assert len([i for i in after.canvasItems if i.id not in before])==1
    refreshed=next(d for d in after.editorDocuments if d.id==node.binding.objectRef.id)
    assert len(refreshed.data.tracks[0].clips)==2

@pytest.mark.anyio
async def test_export_selected_clips_publishes_detached_canvas_videos(project,tmp_path,monkeypatch):
    service,generation,provider,doc,cid=setup(project,tmp_path)
    pid=doc.projectId
    source=tmp_path/'cuts.mp4'
    media.ffmpeg('-f','lavfi','-i','testsrc2=size=160x96:rate=25','-f','lavfi','-i','sine=frequency=440:sample_rate=48000',
        '-t',1.6,'-c:v','libx264','-pix_fmt','yuv420p','-c:a','aac',source)
    ref=service.stage(pid,doc,source,uuid4())
    segments=[dict(id=uuid4(),start=0,end=.8,intent='keep'),dict(id=uuid4(),start=.8,end=1.6,intent='keep')]
    doc=service.save(doc,{**doc.data.model_dump(),'source':ref,'duration':1.6,'fps':25,'width':160,'height':96,'segments':segments},session=project[2])
    import shutil as _shutil
    monkeypatch.setattr(CharacterWorkshop,'output_pieces',lambda self,doc,segment,source,folder:(
        [(segment.start,segment.end,source,True)],[doc.data.source]))
    monkeypatch.setattr(media,'compose',lambda source,pieces,fps,width,height,output,folder:_shutil.copyfile(source,output))
    before={i.id for i in service.projects.snapshot(pid).canvasItems}
    # Only the second clip is exported.
    doc=await service.action(pid,doc.id,dict(action='exportClips',operationId=str(uuid4()),revision=doc.revision,
        segmentIds=[str(segments[1]['id'])]),project[2])
    state=service.projects.snapshot(pid)
    nodes=[i for i in state.canvasItems if i.id not in before]
    assert len(nodes)==1 and nodes[0].kind=='video',nodes
    node=nodes[0]
    asset=next(a for a in state.assets if a.id==node.binding.objectRef.assetId)
    # No source item means the canvas draws no line back to the workshop.
    assert asset.provenance.sourceItemId is None
    assert node.binding.role=='material'
    owner=next(i for i in state.canvasItems if i.kind=='character_workshop')
    assert node.position.y>owner.position.y+owner.height
    # Exporting it again refreshes the same node instead of adding another.
    doc=await service.action(pid,doc.id,dict(action='exportClips',operationId=str(uuid4()),revision=doc.revision,
        segmentIds=[str(segments[1]['id'])]),project[2])
    after=service.projects.snapshot(pid)
    assert len([i for i in after.canvasItems if i.id not in before])==1

@pytest.mark.anyio
async def test_export_source_clip_keeps_exact_original_picture_and_audio(project,tmp_path):
    from opendirector.media.probe import probe_file
    service,generation,provider,doc,_=setup(project,tmp_path)
    pid=doc.projectId
    try:
        source=tmp_path/'shots.mp4';scene_colors(source,audio=True)
        ref=service.stage(pid,doc,source,uuid4())
        segments=[dict(id=uuid4(),start=i*.5,end=(i+1)*.5) for i in range(3)]
        doc=service.save(doc,{**doc.data.model_dump(),'source':ref,'duration':1.5,'fps':30,'width':160,'height':96,'segments':segments},session=project[2])
        assert not doc.data.segments[1].bindings and not doc.data.runs
        before={i.id for i in service.projects.snapshot(pid).canvasItems}
        operation=dict(action='exportSourceClip',operationId=str(uuid4()),revision=doc.revision,segmentId=str(segments[1]['id']))
        exported=await service.action(pid,doc.id,operation,project[2])
        state=service.projects.snapshot(pid)
        node, = [i for i in state.canvasItems if i.id not in before]
        assert node.kind=='video' and node.binding.role=='material' and node.title.endswith(' · 02')
        asset=next(a for a in state.assets if a.id==node.binding.objectRef.assetId)
        assert asset.provenance.sources==(ref,) and asset.provenance.sourceItemId is None
        output=tmp_path/'source-export.mp4';service.copy(pid,node.binding.objectRef,output)
        assert probe_file(output,'video')['hasAudio']
        assert media.facts(output)['duration']==pytest.approx(.5,abs=1/30)
        frame=tmp_path/'source-export.png'
        for at in (0,.49):
            media.frame(output,at,frame)
            assert center_color(frame)==2  # Blue middle shot, not the red or green neighbours.
        assert exported.data.segments==doc.data.segments and not exported.data.runs
        assert not exported.data.export and not provider.calls
        assert (await service.action(pid,doc.id,operation,project[2])).revision==exported.revision
    finally:
        await service.close();await generation.close()


@pytest.mark.anyio
@pytest.mark.parametrize('invalid', ['wrong_id', 'duplicate', 'missing', 'own_reference', 'own_section'])
async def test_prompt_writer_keeps_reference_and_identity_slots_authoritative(monkeypatch, invalid):
    from opendirector.integrations import workshop_prompt_writer as writer

    payload = {'entries': [{'id': 'existing-track'}]}
    valid = {'id': 'existing-track', 'direction': 'Replace the person behind the railing in place.'}
    directions = {
        'wrong_id': [{**valid, 'id': 'another-track'}],
        'duplicate': [valid, valid],
        'missing': [],
        'own_reference': [{**valid, 'direction': 'Use <Picture 4> as the opening view.'}],
        'own_section': [{**valid, 'direction': 'summary: Render another person.'}],
    }
    fake_chat = AsyncMock(return_value=json.dumps({'directions': directions[invalid]}))
    monkeypatch.setattr(writer, 'adapter_for', lambda _: type('FixtureAdapter', (), {'chat': fake_chat})())
    with pytest.raises(ValueError):
        await writer.write_directions({}, 'video', payload, 'en', 5000)
    assert fake_chat.await_count == 1


@pytest.mark.anyio
@pytest.mark.parametrize('truncated', [False, True])
async def test_prompt_writer_retries_json_or_length_without_changing_the_inputs(monkeypatch, truncated):
    from opendirector.domain.generation import GenerationError, GenerationFailure
    from opendirector.integrations import workshop_prompt_writer as writer

    failure = GenerationError(GenerationFailure(category='protocol', stage='check', providerCode='chat_output_length',
        message='Output limit', suggestion='Increase the output budget.')) if truncated else '{"directions":['
    reply = '```JSON\n{"directions":[{"id":"track","direction":"Give the replacement a sturdier build."}]}\n```'
    chat = AsyncMock(side_effect=[failure, reply])
    monkeypatch.setattr(writer, 'adapter_for', lambda _: type('FixtureAdapter', (), {'chat': chat})())
    config = {'modelId': 'MiniMax-M3.1-Flash', 'url': 'https://api.minimax.cn/v1'}
    payload = {'entries': [{'id': 'track'}], 'rules': 'Give the replacement a sturdier build.'}
    assert await writer.write_directions(config, 'video', payload, 'en', 5000) == {'track': payload['rules']}
    first, second = (call.args[1] for call in chat.await_args_list)
    assert first.messages == second.messages and not first.thinking and not second.thinking
    assert (first.max_tokens, second.max_tokens) == (4096, 8192 if truncated else 4096)


@pytest.mark.anyio
async def test_resume_after_prompt_writer_failure_reuses_the_analysis_and_original_rules(project, tmp_path, monkeypatch):
    from opendirector.integrations.model_adapters import OpenAIChat

    service, generation, provider, doc, cid = setup(project, tmp_path)
    analyses, rules = [], []

    async def chat(self, config, request):
        if fixture := writer_fixture(request):
            _, payload = fixture
            rules.append(payload['rules'])
            return '{"directions":[' if len(rules) <= 2 else writer_response(request)
        instructions = request.messages[0]['content'][0]['text']
        mapping, = json.loads(instructions.split('User mapping: ')[1].split('. Internal scene cuts:')[0])
        analyses.append(mapping['sourceObjectId'])
        return json.dumps({'objects': [dict(sourceObjectId=mapping['sourceObjectId'],
            targetCharacterId=mapping['targetCharacterId'], anchorIds=[a['id'] for a in mapping['anchors']],
            sourceDescription='A person by the railing', targetDescription='A broad-shouldered person',
            temporalObservations=[])], 'unresolvedIssues': []})

    async def action(name, **extra):
        current = service.get(doc.projectId, doc.id)
        return await service.action(doc.projectId, doc.id, dict(action=name, operationId=str(uuid4()),
            revision=current.revision, **extra), project[2])

    async def finish():
        await asyncio.wait_for(asyncio.gather(*list(service.workers.values())), 30)
        return service.get(doc.projectId, doc.id).data.runs[-1]

    monkeypatch.setattr(OpenAIChat, 'chat', chat)
    requirement = 'Make the character taller and sturdier.'
    try:
        segment = dict(id=uuid4(), start=0, end=.8, rules=requirement)
        doc = service.save(doc, {**doc.data.model_dump(), 'duration': .8, 'segments': [segment]}, session=project[2])
        sid = str(doc.data.segments[0].id)
        await action('anchor', segmentId=sid, characterId=str(cid), time=.2, box=dict(x=.1,y=.1,width=.5,height=.8))
        await action('generate', segmentId=sid, useKeyframePreviews=False)
        failed = await finish()
        assert failed.error == 'workshop_prompt_write' and failed.analysis and not failed.jobId
        assert not provider.calls and rules == [requirement, requirement]

        await action('resume', runId=str(failed.id))
        completed = await finish()
        assert completed.id == failed.id and completed.status == 'succeeded'
        assert requirement in completed.prompt
        assert len(analyses) == 1 and rules == [requirement] * 3
        assert [call['kind'] for call in provider.calls] == ['video']
    finally:
        await service.close()
        await generation.close()
