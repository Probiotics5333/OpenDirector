"""Check the real multipart boundary without running a remote video model."""
import asyncio
import json
import subprocess
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest

from generation_helpers import command, new_project, settled
from opendirector.agent.tools import AgentTools
from opendirector.application.creation.creation_generation import CreationGeneration
from opendirector.application.media_tools.creation_tool_assets import CreationToolAssets
from opendirector.domain.input_rules import input_rules
from opendirector.infrastructure.model_configs import ModelConfigs
from opendirector.integrations.providers import GenerationProviders
from test_model_configs import make_api_case, payload
from test_vllm_omni_h3 import multipart, png

pytestmark = pytest.mark.cpu


def options(adapter, modes):
    return dict(videoAdapter=adapter, videoInputs=dict(source="manual", interface=adapter,
                                                       sampling="default", modes=modes))


@pytest.mark.parametrize('choice', ['auto', 'magi2'])
def test_input_plan_owns_the_format_across_restarts_and_partial_updates(tmp_path, choice):
    config = payload('video', modelId='alias', protocol='vllm_omni', connectionType='self_hosted')
    plan = dict(source='manual', interface=choice, resolvedFormat='magi2', modes=['image'])
    with make_api_case(tmp_path) as (client, store):
        created = client.post('/api/model-configs', json={**config, 'videoInputs': plan})
        assert created.is_success, created.text
        path = ModelConfigs(store.repository).path
        row, = json.loads(path.read_text(encoding='utf-8'))['models']
        assert 'videoAdapter' not in row
        assert row['videoInputs'] == dict(plan, sampling='default')
    with make_api_case(tmp_path) as (client, _):
        saved, = client.get('/api/model-configs').json()
        assert saved['videoAdapter'] == 'magi2'
        assert saved['inputRules']['videoInputs'] == row['videoInputs']
        endpoint = '/api/model-configs/' + saved['id']
        assert client.patch(endpoint, json=config).is_success
        before = path.read_bytes()
        for invalid in [
            dict(videoAdapter='omni_references'),
            dict(videoInputs=dict(plan, interface='standard')),
            dict(videoInputs=plan, videoAdapter='omni_references'),
            dict(videoInputs=dict(plan, resolvedFormat='fasth3_dual')),
        ]:
            assert client.patch(endpoint, json={**config, **invalid}).status_code == 422
            assert path.read_bytes() == before
        change = dict(plan, interface='omni_references', resolvedFormat='omni_references')
        updated = client.patch(endpoint, json={**config, 'videoInputs': change})
        assert updated.json()['videoAdapter'] == 'omni_references'


@pytest.mark.parametrize('adapter', ['omni_references', 'magi2', 'minimax_h3', 'fasth3'])
def test_legacy_auto_format_is_preserved_until_next_write(tmp_path, adapter):
    configs = ModelConfigs(tmp_path)
    saved = configs.save('video', 'https://omni.test/v1', 'alias', 'test', protocol='vllm_omni',
                         connection_type='self_hosted', video_adapter=adapter)
    document = json.loads(configs.path.read_text(encoding='utf-8'))
    row, = document['models']
    row['videoAdapter'] = adapter
    row['videoInputs'] = dict(source='service', interface='auto', modes=['image'])
    configs.path.write_text(json.dumps(document), encoding='utf-8')
    before = configs.path.read_bytes()
    configs = ModelConfigs(tmp_path)
    plan = configs.resolve(saved['id'], 'video')['videoInputs']
    assert plan['resolvedFormat'] == adapter and plan['interface'] == 'auto'
    assert configs.path.read_bytes() == before
    configs.save_many('video', 'https://omni.test/v1', ['alias'], '', config_id=saved['id'],
                      protocol='vllm_omni', connection_type='self_hosted')
    migrated, = json.loads(configs.path.read_text(encoding='utf-8'))['models']
    assert migrated['videoInputs'] == plan
    assert 'videoAdapter' not in migrated


def test_connection_rejects_conflicting_video_group_and_preserves_other_kinds(tmp_path):
    video = dict(kind='video', protocol='vllm_omni', modelIds=['first', 'second'])
    plan = dict(source='manual', interface='auto', resolvedFormat='magi2', modes=['image'])
    video['modelOptions'] = {name: dict(videoInputs=plan) for name in video['modelIds']}
    endpoint = '/api/model-configs/connections'
    request = dict(connectionType='self_hosted', url='https://omni.test/v1', apiKey='test', entries=[video])
    with make_api_case(tmp_path) as (client, _):
        saved = client.post(endpoint, json=request).raise_for_status().json()
        assert len(saved['saved']) == 2
        before = client.get('/api/model-configs').json()
        video['modelOptions']['first'] = dict(videoInputs=dict(plan, resolvedFormat='omni_references'))
        video['modelOptions']['second'] = dict(videoInputs=plan, videoAdapter='standard')
        request.update(providerId=saved['providerId'], entries=[dict(kind='agent', modelIds=['chat']), video])
        receipt = client.post(endpoint, json=request).raise_for_status().json()
        assert [row['kind'] for row in receipt['saved']] == ['agent']
        assert [error['code'] for error in receipt['rejected']] == ['video_input_format']
    with make_api_case(tmp_path) as (client, _):
        models = client.get('/api/model-configs').json()
        assert [row for row in models if row['kind'] == 'video'] == before


def test_video_formats_round_trip_and_reject_incompatible_batch(tmp_path):
    model = 'my-video'
    config = payload('video', modelId=model, protocol='vllm_omni', connectionType='self_hosted')
    mixed = options('omni_references', ['text', 'image', 'video', 'first'])
    audio = options('magi2', ['audio'])
    with make_api_case(tmp_path) as (client, _):
        result = client.post('/api/model-configs', json={**config, **mixed})
        assert result.is_success, result.text
        config_id = result.json()['id']
        batch = dict(config, configId=config_id, modelIds=[model, 'audio-model'],
                     modelOptions={model: mixed, 'audio-model': audio})
        result = client.post('/api/model-configs/batch', json=batch)
        assert result.is_success, result.text
    with make_api_case(tmp_path) as (client, _):
        saved = {row['modelId']: row for row in client.get('/api/model-configs').json()}
        rules = saved[model]['inputRules']
        assert rules['videoInputs'] == dict(mixed['videoInputs'], resolvedFormat='omni_references')
        assert rules['videoModes'] == ['reference', 'first_frame']
        assert rules['allowedKinds'] == ['text', 'image', 'video']
        assert saved['audio-model']['inputRules']['audioReferenceStandalone']
        for invalid in [
            dict(videoInputs=dict(mixed['videoInputs'], resolvedFormat='magi2')),
            options('standard', ['image']), options('omni_references', ['last']), options('auto', ['video']),
            options('omni_references', ['text', 'audio']), options('magi2', ['pair']),
            {**options('magi2', ['image']), 'videoAdapter': 'omni_references'},
            {**options('omni_references', ['image']), 'videoAdapter': 'magi2'},
            {**options('standard', ['first']), 'videoAdapter': 'minimax_h3'},
            {**options('h3', ['first']), 'videoAdapter': 'standard'},
            {**options('magi2', ['image']), 'videoAdapter': 'fasth3_dual'},
            {**options('h3', ['audio']), 'videoAdapter': 'fasth3_dual'},
            {**options('h3', ['image']), 'videoAdapter': 'fasth3_dual'},
        ]:
            single = client.patch(f'/api/model-configs/{config_id}', json={**config, **invalid})
            assert single.status_code == 422
            assert {row['modelId']: row for row in client.get('/api/model-configs').json()} == saved
            batch['modelOptions'] = {model: options('standard', ['text']), 'audio-model': invalid}
            failed = client.post('/api/model-configs/batch', json=batch)
            assert failed.status_code == 422
            assert {row['modelId']: row for row in client.get('/api/model-configs').json()} == saved


def test_legacy_dual_without_input_plan_keeps_both_frame_roles(tmp_path):
    config = payload("video", modelId="legacy", protocol="vllm_omni", connectionType="self_hosted",
                     videoAdapter="fasth3_dual")
    with make_api_case(tmp_path) as (client, _):
        created = client.post('/api/model-configs', json=config)
        assert created.is_success, created.text
        batch = dict(config, configId=created.json()['id'], modelIds=[config['modelId']])
        updated = client.post('/api/model-configs/batch', json=batch)
        assert updated.is_success, updated.text
    with make_api_case(tmp_path) as (client, _):
        saved, = client.get('/api/model-configs').json()
        assert saved['videoAdapter'] == 'fasth3_dual'
        assert not saved['inputRules'].get('videoInputs')
        assert saved['inputRules']['frameRoles'] == ['first_frame', 'last_frame']


@pytest.mark.parametrize("adapter,mode,kinds,field,extra", [
    ('standard', 'reference', [], None, None),
    ('omni_references', 'reference', ['image', 'video', 'audio'], 'input_references', None),
    ('omni_references', 'first_frame', ['image'], 'input_reference', None),
    ('magi2', 'reference', [], None, None),
    ('magi2', 'first_frame', ['image'], 'input_references', {'first_frame': 0}),
    ('magi2', 'reference', ['audio'], 'input_references',
     {'first_frame': False, 'reference_groups': [{'audio': 0}]}),
    ('magi2', 'reference', ['image', 'video', 'image', 'audio'], 'input_references',
     {'first_frame': False, 'reference_groups': [{'image': 0}, {'video': 0}, {'image': 1}, {'audio': 0}]}),
])
def test_omni_multipart(adapter, mode, kinds, field, extra):
    modes = ['text', 'first'] if adapter == 'standard' else ['text', 'image', 'video', 'audio', 'first']
    config = dict(kind='video', modelId='my-video', protocol='vllm_omni', url='http://localhost:18091/v1',
                  apiKey='', authMode='none', videoInputs=dict(source='service', interface='auto',
                                                              resolvedFormat=adapter, modes=modes))
    assert input_rules(config)['videoModes'] == ['reference', 'first_frame']
    assets = {}
    content = [dict(type='text', text='Test')]
    for index, kind in enumerate(kinds):
        key = str(uuid4())
        extension = {'image': 'png', 'audio': 'wav', 'video': 'mp4'}[kind]
        name = f'{index}.{extension}'
        meta = dict(id=key, name=name, kind=kind, type=f'{kind}/{extension}', fingerprint='fixture',
                    width=16, height=12, durationMs=4000)
        assets[key] = (png() if kind == 'image' else kind.encode(), meta)
        content.append(dict(type='reference', assetId=key, name=name))
    task = dict(kind='video', projectId='owner', prompt='Test', promptContent=content,
                referenceIds=list(assets), videoMode=mode, parameters={'duration': 4})

    def handle(request):
        if request.method == 'POST':
            assert request.url.path == '/v1/videos'
            form, uploads = multipart(request)
            assert form['model'] == 'my-video'
            assert form['seconds'] == '4'
            assert set(form) <= {'model', 'prompt', 'seconds', 'extra_params', '_multipart'}
            assert [(part, mime.split('/')[0]) for part, _, mime in uploads] == [(field, k) for k in kinds]
            assert json.loads(form.get('extra_params', 'null')) == extra
            if extra is not None:
                assert type(json.loads(form['extra_params'])['first_frame']) is type(extra['first_frame'])
            if adapter == 'magi2' and mode == 'reference':
                assert form['prompt'] == 'Test' + ''.join(f'ref_{n+1}' for n in range(len(kinds)))
            return httpx.Response(200, json={'id': 'job'})
        if request.url.path.endswith('/content'):
            return httpx.Response(200, content=b'generated')
        return httpx.Response(200, json={'status': 'completed'})

    async def submitted(job):
        assert job == 'job'

    provider = GenerationProviders(SimpleNamespace(asset=lambda owner, key: assets[key]),
                                   httpx.MockTransport(handle), poll_interval=0)
    assert asyncio.run(provider.generate(config, task, submitted)) == ('mp4', b'generated')


@pytest.mark.parametrize('source', ['canvas', 'agent'])
def test_submit_reference_through_shared_command(tmp_path, source):
    project = new_project(tmp_path)
    projects, pid, session = project
    configs = ModelConfigs(tmp_path)
    model = configs.save('video', 'http://localhost:18091/v1', 'custom', '', connection_type='self_hosted',
                         protocol='vllm_omni', auth_mode='none', video_adapter='magi2',
                         video_inputs=options('magi2', ['image'])['videoInputs'], capability_auto_check=False)
    image = CreationToolAssets(projects).import_file(str(pid), str(uuid4()), 'test.png', png(), session)
    clip = tmp_path / 'clip.mp4'
    subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=s=160x90:r=12:d=2',
                    '-pix_fmt', 'yuv420p', '-c:v', 'libx264', str(clip)], check=True)
    posts = []

    def wire(request):
        if request.method == 'POST':
            posts.append(multipart(request))
            return httpx.Response(200, json={'id': 'sample'})
        if request.url.path.endswith('/content'):
            return httpx.Response(200, content=clip.read_bytes())
        return httpx.Response(200, json={'status': 'completed'})

    async def submit():
        runner = CreationGeneration(projects, configs)
        runner.provider = GenerationProviders(runner.store, httpx.MockTransport(wire), poll_interval=0)
        try:
            params = {'videoMode': 'reference'}
            rejected = runner.prepare(command(project, model, parameters=params), session=session)
            assert rejected.status == 'rejected' and not projects.snapshot(pid).jobs and not posts
            request = command(project, model, parameters=params, references=[image['id']])
            if source == 'agent':
                args = request.model_dump(mode='json', exclude={'commandId', 'projectId'})
                result = await AgentTools(projects, runner, configs).execute(
                    pid, uuid4(), session, 'reference', 'execute_command', args, [], None)
                assert result['status'] == 'accepted', result
            else:
                result = await runner.execute(request, session=session)
                assert result.status == 'accepted', result
            await settled(runner)
            job = projects.snapshot(pid).jobs[-1]
            assert job.status == 'succeeded' and job.adopted, job
            (fields, uploads), = posts
            assert fields['model'] == 'custom'
            assert json.loads(fields['extra_params']) == {'first_frame': False, 'reference_groups': [{'image': 0}]}
            assert [(key, mime) for key, _, mime in uploads] == [('input_references', 'image/png')]
        finally:
            await runner.close()

    asyncio.run(submit())
