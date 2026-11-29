import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
import threading
import time
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest

from opendirector.agent.native import NativeRuntime
from opendirector.infrastructure.local_projects import LocalProjects
from opendirector_api.main import create_app
from opendirector_api import agent


pytestmark = pytest.mark.cpu
runtime_stream = agent.AgentRuntimes.stream


def frames(response):
    return [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith('data: ')]


async def empty_skills(*args):
    return []


@pytest.fixture
def assistant(tmp_path, monkeypatch):
    contexts = []
    async def stream(self, run):
        contexts.append(run.messages)
        yield {'type': 'delta', 'text': '先检查。'}
        yield {'type': 'tool', 'id': 'a', 'name': 'read_project', 'status': 'running'}
        yield {'type': 'tool', 'id': 'b', 'name': 'read_project', 'status': 'running'}
        yield {'type': 'tool', 'id': 'a', 'name': 'read_project', 'status': 'complete'}
        yield {'type': 'tool', 'id': 'b', 'name': 'read_project', 'status': 'failed', 'error': '读取失败'}
        yield {'type': 'delta', 'text': '\n已检查。'}
    monkeypatch.setattr(agent.AgentRuntimes, 'stream', stream)
    monkeypatch.setattr(agent, 'runtime_available', lambda _: True)
    monkeypatch.setattr(agent, 'skills', empty_skills)
    from opendirector.infrastructure.model_configs import ModelConfigs
    config = {'id': str(uuid4()), 'modelId': 'test-model', 'kind': 'agent', 'url': 'http://models.test/v1',
              'connectionType': 'api', 'protocol': 'openai', 'authMode': 'none', 'apiKey': ''}
    monkeypatch.setattr(ModelConfigs, 'resolve', lambda *args: dict(config))
    with TestClient(create_app(LocalProjects(tmp_path)), headers={
        'X-OpenDirector-Request': '1', 'X-OpenDirector-Session': str(uuid4())}) as client:
        pid = str(uuid4())
        root = f'/api/creation/projects/{pid}'
        assert client.post(root + '/commands', json={'type': 'project.create', 'projectId': pid,
            'commandId': str(uuid4()), 'payload': {'name': '多对话'}}).status_code == 200
        assert client.post(root + '/open').status_code == 200
        yield client, root + '/assistant', contexts


def send(client, path, conversation_id, text):
    response = client.post(path + '/turns', json={'id': str(uuid4()), 'runtime': 'default',
        'conversationId': conversation_id, 'text': text})
    assert response.status_code == 200, response.text
    return response


def test_citation_metadata_streams_and_persists_without_changing_raw_text_or_offsets(assistant, monkeypatch, tmp_path):
    client, path, _ = assistant
    source = {'id': 'turn1search0', 'url': 'https://example.test/source', 'title': 'Source'}
    prefix = '🌊结论\ue200cite\ue202turn1'
    suffix = 'search0\ue201'
    async def stream(self, run):
        yield {'type': 'sources', 'sources': [source]}
        yield {'type': 'delta', 'text': prefix}
        yield {'type': 'delta', 'text': suffix}
        yield {'type': 'tool', 'id': 'check', 'name': 'read_project', 'status': 'complete'}
        yield {'type': 'delta', 'text': '\nDone'}
    monkeypatch.setattr(agent.AgentRuntimes, 'stream', stream)
    cid = client.get(path).json()['conversationId']
    events = frames(send(client, path, cid, 'Search'))
    assert next(event for event in events if event['type'] == 'sources')['sources'] == [source]
    saved = events[-1]['conversation']['messages'][-1]
    assert saved['sources'] == [source]
    assert saved['text'] == prefix + suffix + '\nDone'
    assert saved['tools'][0]['textOffset'] == len(prefix + suffix)
    assert client.get(path).json()['messages'][-1] == saved
    disk = next(tmp_path.glob('**/agent-runs/conversation.json'))
    assert json.loads(disk.read_text(encoding='utf-8'))['messages'][-1] == saved
    # Archiving and restoring the conversation retains metadata too.
    assert client.post(path + '/conversations', json={'id': str(uuid4())}).status_code == 200
    restored = client.post(path + f'/conversations/{cid}/activate').json()
    assert restored['messages'][-1] == saved

    # A resumed native session can cite an earlier search without running it again.
    async def reuse(self, run):
        yield {'type': 'delta', 'text': 'Again\ue200cite\ue202turn1search0\ue201'}
    monkeypatch.setattr(agent.AgentRuntimes, 'stream', reuse)
    again = frames(send(client, path, cid, 'Continue'))
    assert next(event for event in again if event['type'] == 'sources')['sources'] == [source]
    assert again[-1]['conversation']['messages'][-1]['sources'] == [source]


def test_assistant_can_load_and_save_without_replaying_canvas_history(assistant, monkeypatch):
    from opendirector.infrastructure.creation_projects import CreationProjects

    client, path, _ = assistant
    original = client.get(path).json()['conversationId']
    assert frames(send(client, path, original, '已保存的对话'))[-1]['error'] is None

    def slow_history(*args):
        pytest.fail('Assistant operations should not replay canvas history under the catalog lock')

    monkeypatch.setattr(CreationProjects, '_history', slow_history)
    saved = client.get(path)
    assert saved.status_code == 200
    assert saved.json()['messages'][0]['text'] == '已保存的对话'
    assert client.get(path + '/runtimes?probe=false').status_code == 200
    listing = client.get(path + '/conversations')
    assert listing.status_code == 200
    assert listing.json()['activeId'] == original
    draft = client.put(path + '/draft', json={'conversationId': original, 'draft': '继续创作', 'runtime': 'codex'})
    assert draft.status_code == 200
    assert client.get(path).json()['draft'] == '继续创作'
    assert client.post(path + '/conversations', json={'id': str(uuid4())}).status_code == 200
    assert client.post(path + f'/conversations/{original}/activate').json()['runtime'] == 'codex'


def test_threads_keep_drafts_history_and_independent_context(assistant):
    client, path, contexts = assistant
    first = client.get(path).json()
    assert first['conversationId']
    assert frames(send(client, path, first['conversationId'], '旧故事'))[-1]['error'] is None
    assert client.put(path + '/draft', json={'conversationId': first['conversationId'],
        'draft': '保留草稿', 'runtime': 'default'}).status_code == 200
    new_id = str(uuid4())
    second = client.post(path + '/conversations', json={'id': new_id}).json()
    assert second['messages'] == [] and second['runtime'] == 'default'
    assert frames(send(client, path, new_id, '新故事'))[-1]['error'] is None
    assert '旧故事' not in json.dumps(contexts[-1], ensure_ascii=False)
    listing = client.get(path + '/conversations').json()
    assert {item['title'] for item in listing['items']} == {'旧故事', '新故事'}
    restored = client.post(path + f"/conversations/{first['conversationId']}/activate").json()
    assert restored['draft'] == '保留草稿' and len(restored['messages']) == 2
    assert client.get(path).json() == restored
    tools = restored['messages'][-1]['tools']
    assert [(item['id'], item['status'], item['textOffset']) for item in tools] == [('a', 'complete', 4), ('b', 'failed', 4)]


def test_create_reuses_an_empty_active_session_instead_of_accumulating(assistant):
    """#246: New conversation is idempotent while the current session is empty."""
    client, path, _ = assistant
    first = client.get(path).json()
    assert first['messages'] == []
    assert first['draft'] == ''
    first_id = first['conversationId']
    again = client.post(path + '/conversations', json={'id': str(uuid4())})
    assert again.status_code == 200, again.text
    assert again.json()['conversationId'] == first_id
    assert again.json()['messages'] == []
    third = client.post(path + '/conversations', json={'id': str(uuid4())})
    assert third.status_code == 200, third.text
    assert third.json()['conversationId'] == first_id
    listing = client.get(path + '/conversations').json()
    assert listing['activeId'] == first_id
    assert listing['items'] == [
        {'id': first_id, 'title': None, 'messageCount': 0, 'hasDraft': False},
    ]
    # Whitespace-only draft is still an empty session and must be reused.
    assert client.put(path + '/draft', json={'conversationId': first_id,
        'draft': '   \n\t'}).status_code == 200
    reused = client.post(path + '/conversations', json={'id': str(uuid4())})
    assert reused.status_code == 200
    assert reused.json()['conversationId'] == first_id
    # A real draft is kept and archived when starting a new session.
    assert client.put(path + '/draft', json={'conversationId': first_id,
        'draft': '要保留的草稿'}).status_code == 200
    created = client.post(path + '/conversations', json={'id': str(uuid4())}).json()
    assert created['conversationId'] != first_id
    items = client.get(path + '/conversations').json()['items']
    assert [item['id'] for item in items] == [created['conversationId'], first_id]
    assert items[1]['hasDraft'] is True
    # After a turn, New must still open a distinct session.
    assert frames(send(client, path, created['conversationId'], '正式提问'))[-1]['error'] is None
    next_id = str(uuid4())
    started = client.post(path + '/conversations', json={'id': next_id}).json()
    assert started['conversationId'] == next_id
    assert len(client.get(path + '/conversations').json()['items']) == 3





def test_reused_create_id_stays_bound_after_draft_and_restart(tmp_path, monkeypatch):
    """A create id that resolved to an empty session must replay to that session."""
    from opendirector.infrastructure.model_configs import ModelConfigs
    monkeypatch.setattr(agent.AgentRuntimes, 'stream', lambda self, run: iter(()))
    monkeypatch.setattr(agent, 'runtime_available', lambda _: True)
    monkeypatch.setattr(agent, 'skills', empty_skills)
    monkeypatch.setattr(ModelConfigs, 'resolve', lambda *args: {'id': str(uuid4()), 'modelId': 'test-model'})
    pid = str(uuid4())
    path = f'/api/creation/projects/{pid}/assistant'
    reuse_id = str(uuid4())
    headers = {'X-OpenDirector-Request': '1', 'X-OpenDirector-Session': str(uuid4())}

    def open_client():
        return TestClient(create_app(LocalProjects(tmp_path)), headers=headers)

    with open_client() as client:
        assert client.post(f'/api/creation/projects/{pid}/commands', json={
            'type': 'project.create', 'projectId': pid, 'commandId': str(uuid4()),
            'payload': {'name': '复用幂等'}}).status_code == 200
        assert client.post(f'/api/creation/projects/{pid}/open').status_code == 200
        first_id = client.get(path).json()['conversationId']
        reused = client.post(path + '/conversations', json={'id': reuse_id})
        assert reused.status_code == 200, reused.text
        assert reused.json()['conversationId'] == first_id
        assert 'reusedCreateIds' not in reused.json()
        assert client.put(path + '/draft', json={'conversationId': first_id,
            'draft': '干预后的草稿'}).status_code == 200
        replayed = client.post(path + '/conversations', json={'id': reuse_id})
        assert replayed.status_code == 200, replayed.text
        assert replayed.json()['conversationId'] == first_id
        assert replayed.json()['draft'] == '干预后的草稿'
        listing = client.get(path + '/conversations').json()
        assert listing['activeId'] == first_id
        assert [item['id'] for item in listing['items']] == [first_id]

    # A new process / app reads the persisted alias after restart.
    with open_client() as client:
        restarted = client.post(path + '/conversations', json={'id': reuse_id})
        assert restarted.status_code == 200, restarted.text
        assert restarted.json()['conversationId'] == first_id
        assert restarted.json()['draft'] == '干预后的草稿'
        assert len(client.get(path + '/conversations').json()['items']) == 1
        other = client.post(path + '/conversations', json={'id': str(uuid4())}).json()
        assert other['conversationId'] != first_id
        # Replaying the bound id still activates the original session, not a third one.
        back = client.post(path + '/conversations', json={'id': reuse_id}).json()
        assert back['conversationId'] == first_id
        assert back['draft'] == '干预后的草稿'
        assert [item['id'] for item in client.get(path + '/conversations').json()['items']] == [
            first_id, other['conversationId']]


def test_whitespace_only_structured_draft_is_reused(assistant):
    """HTTP clients that persist blank text-only draftContent must not accumulate sessions."""
    client, path, _ = assistant
    first_id = client.get(path).json()['conversationId']
    payload = {'conversationId': first_id, 'draft': '  \n',
               'draftContent': [{'type': 'text', 'text': '  \n'}]}
    assert client.put(path + '/draft', json=payload).status_code == 200
    created = client.post(path + '/conversations', json={'id': str(uuid4())})
    assert created.status_code == 200, created.text
    assert created.json()['conversationId'] == first_id
    assert len(client.get(path + '/conversations').json()['items']) == 1
    # A reference or skill part is real unsent content and must be archived.
    assert client.put(path + '/draft', json={'conversationId': first_id, 'draft': '  ',
        'draftContent': [{'type': 'text', 'text': '  '},
                         {'type': 'reference', 'assetId': 'a', 'name': 'clip'}]}).status_code == 200
    started = client.post(path + '/conversations', json={'id': str(uuid4())}).json()
    assert started['conversationId'] != first_id
    items = client.get(path + '/conversations').json()['items']
    assert [item['id'] for item in items] == [started['conversationId'], first_id]


def test_non_string_draft_content_text_does_not_500_on_new(assistant):
    """Accepted non-string text parts must not crash New or be treated as blank."""
    client, path, _ = assistant
    for value in (123, True, {'x': 1}):
        current_id = client.get(path).json()['conversationId']
        saved = client.put(path + '/draft', json={
            'conversationId': current_id, 'draft': '',
            'draftContent': [{'type': 'text', 'text': value}],
        })
        assert saved.status_code == 200, saved.text
        new_id = str(uuid4())
        created = client.post(path + '/conversations', json={'id': new_id})
        assert created.status_code == 200, created.text
        assert created.json()['conversationId'] == new_id
        listing = client.get(path + '/conversations').json()
        assert listing['activeId'] == new_id
        assert current_id in {item['id'] for item in listing['items']}


def test_empty_current_session_can_be_reused_when_history_is_full(assistant):

    """New should not 409 when the active session is empty even at the 100-session cap."""
    client, path, _ = assistant
    current_id = client.get(path).json()['conversationId']
    for index in range(99):
        assert client.put(path + '/draft', json={'conversationId': current_id,
            'draft': f'归档草稿{index}'}).status_code == 200
        created = client.post(path + '/conversations', json={'id': str(uuid4())})
        assert created.status_code == 200, created.text
        current_id = created.json()['conversationId']
    listing = client.get(path + '/conversations').json()
    assert len(listing['items']) == 100
    assert listing['activeId'] == current_id
    reused = client.post(path + '/conversations', json={'id': str(uuid4())})
    assert reused.status_code == 200, reused.text
    assert reused.json()['conversationId'] == current_id
    assert len(client.get(path + '/conversations').json()['items']) == 100
    assert client.put(path + '/draft', json={'conversationId': current_id,
        'draft': '不能再开'}).status_code == 200
    blocked = client.post(path + '/conversations', json={'id': str(uuid4())})
    assert blocked.status_code == 409, blocked.text


def test_conversation_is_empty_ignores_runtime_settings():
    base = {'messages': [], 'draft': '  ', 'assets': [], 'skills': [],
            'thinking': 'high', 'runtime': 'default', 'modelSelections': {'agent': 'x'}}
    assert agent.conversation_is_empty(base)
    assert not agent.conversation_is_empty({**base, 'messages': [{'role': 'user', 'text': 'hi'}]})
    assert not agent.conversation_is_empty({**base, 'draft': '还没发送'})
    assert not agent.conversation_is_empty({**base, 'assets': [{'id': 'a'}]})
    assert not agent.conversation_is_empty({**base, 'skills': ['s']})
    assert not agent.conversation_is_empty({**base, 'draftContent': [{'type': 'text', 'text': '引用'}]})
    assert agent.conversation_is_empty({**base, 'draftContent': [{'type': 'text', 'text': '  \n'}]})
    assert agent.conversation_is_empty({**base, 'draftContent': []})
    assert not agent.conversation_is_empty({**base, 'draftContent': [
        {'type': 'text', 'text': '  '}, {'type': 'skill', 'name': 'lookup'}]})
    assert not agent.draft_content_is_empty([{'type': 'text', 'text': 123}])
    assert not agent.draft_content_is_empty([{'type': 'text', 'text': True}])
    assert not agent.draft_content_is_empty([{'type': 'text', 'text': {'x': 1}}])
    assert not agent.conversation_is_empty({**base, 'draftContent': [{'type': 'text', 'text': 123}]})
    assert not agent.conversation_is_empty({**base, 'draftContent': [{'type': 'text', 'text': True}]})
    assert not agent.conversation_is_empty({**base, 'draftContent': [{'type': 'text', 'text': {'x': 1}}]})
def test_saved_citations_load_trace_sources_on_read_without_rewriting_conversation(assistant, tmp_path):
    client, path, _ = assistant
    cid = client.get(path).json()['conversationId']
    frames(send(client, path, cid, 'Search'))
    disk = next(tmp_path.glob('**/agent-runs/conversation.json'))
    value = json.loads(disk.read_text(encoding='utf-8'))
    turn = value['messages'][0]['id']
    reply = value['messages'][-1]
    reply.pop('sources')
    reply.update(runtime='codex', text='Result\ue200cite\ue202turn1search0\ue201')
    disk.write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')
    source = {'id': 'turn1search0', 'url': 'https://example.test/source', 'title': 'Source'}
    trace = {'native': {'type': 'item.completed', 'item': {'type': 'mcp_tool_call',
        'tool': 'search_service.web_run', 'status': 'completed', 'result': {
            '_meta': {'raw_messages': [{'content': {'ref_id': source['id'], 'url': source['url'], 'title': source['title']}}]}}}}}
    (disk.parent / f'{turn}.codex.jsonl').write_text(json.dumps(trace), encoding='utf-8')
    original = disk.read_bytes()
    loaded = client.get(path).json()['messages'][-1]
    assert loaded['sources'] == [source] and loaded['text'] == reply['text']
    assert disk.read_bytes() == original
    # Activating the already active conversation uses the same projection.
    assert client.post(path + f'/conversations/{cid}/activate').json()['messages'][-1] == loaded
    assert disk.read_bytes() == original


def test_stale_draft_and_stale_turn_cannot_modify_active_thread(assistant):
    client, path, contexts = assistant
    old_id = client.get(path).json()['conversationId']
    # The first session must have content; an empty current session is reused, not archived.
    assert client.put(path + '/draft', json={'conversationId': old_id, 'draft': '先留着'}).status_code == 200
    new_id = str(uuid4())
    created = client.post(path + '/conversations', json={'id': new_id})
    assert created.status_code == 200, created.text
    assert created.json()['conversationId'] == new_id
    for old in ({'conversationId': old_id}, {}):
        assert client.put(path + '/draft', json={**old, 'draft': '旧草稿'}).status_code == 409
    result = frames(send(client, path, old_id, '迟到的消息'))[-1]
    assert result['error'] and result['conversation'] is None
    assert not contexts
    current = client.get(path).json()
    assert current['conversationId'] == new_id and current['messages'] == []
    assert client.post(path + f'/conversations/{uuid4()}/activate').status_code == 404
    assert client.post(path + '/conversations', json={'id': str(uuid4())},
        headers={'X-OpenDirector-Session': str(uuid4())}).status_code == 409


def test_history_identifies_unsent_drafts_and_replays_creation_without_duplicates(assistant):
    client, path, _ = assistant
    first = client.get(path).json()['conversationId']
    assert client.put(path + '/draft', json={'conversationId': first,
        'draft': '海边短片草稿\n第二行', 'thinking': 'high'}).status_code == 200
    second = str(uuid4())
    created = client.post(path + '/conversations', json={'id': second}).json()
    assert created['draft'] == '' and created['thinking'] == 'high'
    assert client.post(path + '/conversations', json={'id': second}).json() == created
    items = client.get(path + '/conversations').json()['items']
    assert items == [
        {'id': second, 'title': None, 'messageCount': 0, 'hasDraft': False},
        {'id': first, 'title': '海边短片草稿', 'messageCount': 0, 'hasDraft': True},
    ]
    restored = client.post(path + f'/conversations/{first}/activate').json()
    assert restored['draft'] == '海边短片草稿\n第二行'


def test_running_turn_blocks_switch_and_new_thread(assistant, monkeypatch):
    client, path, _ = assistant
    started, release = threading.Event(), threading.Event()
    async def stream(self, run):
        started.set()
        await asyncio.to_thread(release.wait, 10)
        yield {'type': 'delta', 'text': '完成'}
    monkeypatch.setattr(agent.AgentRuntimes, 'stream', stream)
    old_id = client.get(path).json()['conversationId']
    with ThreadPoolExecutor() as pool:
        pending = pool.submit(send, client, path, old_id, '等待')
        try:
            assert started.wait(5)
            assert client.post(path + '/conversations', json={'id': str(uuid4())}).status_code == 409
            assert client.post(path + f'/conversations/{old_id}/activate').status_code == 409
        finally:
            release.set()
        assert frames(pending.result())[-1]['error'] is None


def test_inline_skill_position_survives_conversation_switch(assistant):
    client, path, _ = assistant
    original = client.get(path).json()
    content = [{'type': 'text', 'text': '先保留这段 '}, {'type': 'skill', 'name': 'character-replacement'}, {'type': 'text', 'text': ' 再补充说明'}]
    response = client.put(path + '/draft', json={'conversationId': original['conversationId'],
        'draft': '先保留这段 /character-replacement 再补充说明', 'draftContent': content,
        'skills': ['character-replacement']})
    assert response.status_code == 200
    assert client.post(path + '/conversations', json={'id': str(uuid4())}).status_code == 200
    restored = client.post(path + f"/conversations/{original['conversationId']}/activate").json()
    assert restored['draftContent'] == content
    assert restored['skills'] == ['character-replacement']


def test_image_reference_reaches_runtime_with_media_metadata(assistant):
    from io import BytesIO
    from PIL import Image

    client, path, contexts = assistant
    base = path.removesuffix('/assistant')
    handle = str(uuid4())
    image = BytesIO()
    Image.new('RGB', (13, 7), 'purple').save(image, format='PNG')
    uploaded = client.put(base + '/uploads/' + handle, content=image.getvalue(),
        headers={'X-Asset-Name': 'portrait.png'})
    assert uploaded.status_code == 200, uploaded.text
    imported = client.post(base + '/commands', json={'type': 'asset.import',
        'commandId': str(uuid4()), 'projectId': base.rsplit('/', 1)[-1],
        'payload': {'uploadHandle': handle, 'name': 'portrait.png', 'expectedKind': 'image'}})
    assert imported.status_code == 200, imported.text
    asset_id = imported.json()['changed'][0]['id']
    response = client.post(path + '/turns', json={'id': str(uuid4()), 'runtime': 'default',
        'text': '使用这张人物参考', 'assets': [asset_id]})
    assert response.status_code == 200, response.text
    assert frames(response)[-1]['error'] is None
    message = client.get(path).json()['messages'][0]
    assert message['assets'][0]['type'] == 'image/png'
    prompt = contexts[-1][-1]['content']
    assert asset_id in prompt and 'portrait.png' in prompt
    assert '"width": 13' in prompt and '"height": 7' in prompt
    assert 'not visual observations' in prompt
    references = json.loads(prompt.split('Referenced project assets: ', 1)[1].split('\n', 1)[0])
    from pathlib import Path
    assert Path(references[0]['path']).is_absolute()
    assert Path(references[0]['path']).read_bytes() == image.getvalue()
    conversation_id = client.get(path).json()['conversationId']
    assert frames(send(client, path, conversation_id, '继续使用刚才的参考'))[-1]['error'] is None
    assert contexts[-1][0]['content'].split('\nReferenced project assets: ', 1)[1].split('\n', 1)[0] == json.dumps(references, ensure_ascii=False)


def test_stop_releases_project_after_saving_partial_reply(assistant, monkeypatch, tmp_path):
    client, path, _ = assistant
    started = threading.Event()
    sessions = []
    async def stream(self, run):
        sessions.append(run.session)
        yield {'type': 'delta', 'text': '保留部分回复'}
        started.set()
        await asyncio.Event().wait()
    monkeypatch.setattr(agent.AgentRuntimes, 'stream', stream)
    turn_id = str(uuid4())
    with ThreadPoolExecutor() as pool:
        pending = pool.submit(client.post, path + '/turns', json={
            'id': turn_id, 'runtime': 'default', 'text': '等待'})
        assert started.wait(5)
        assert client.post(path + f'/turns/{turn_id}/stop').status_code == 200
        assert pending.result(timeout=5).status_code == 200
    saved = client.get(path).json()['messages'][-1]
    assert saved['status'] == 'stopped'
    assert saved['text'] == '保留部分回复'
    store = LocalProjects(tmp_path)
    with store.transaction() as db:
        assert db.execute('SELECT 1 FROM sessions WHERE id=?',
                          (store.agent_session_key(sessions[0]),)).fetchone() is None
    assert client.post(path + '/conversations', json={'id': str(uuid4())}).status_code == 200
    async def finished(self, run):
        yield {'type': 'delta', 'text': '新回复'}
    monkeypatch.setattr(agent.AgentRuntimes, 'stream', finished)
    reply = send(client, path, client.get(path).json()['conversationId'], '继续')
    assert frames(reply)[-1]['conversation']['messages'][-1]['text'] == '新回复'


def test_sse_disconnect_keeps_the_run_and_a_new_stream_resumes_it(assistant, monkeypatch):
    """#81: leaving the project closes the stream but must not stop the Agent."""
    client, path, _ = assistant
    release, attached = threading.Event(), threading.Event()
    source = {'id': 'turn1search0', 'url': 'https://example.test/source', 'title': 'Source'}
    async def stream(self, run):
        yield {'type': 'sources', 'sources': [source]}
        yield {'type': 'delta', 'text': '断线前的回复'}
        await asyncio.to_thread(release.wait, 10)
        yield {'type': 'delta', 'text': '，返回后完成'}
    monkeypatch.setattr(agent.AgentRuntimes, 'stream', stream)
    follow, calls = agent.RunEvents.follow, []
    async def counted(self, after=0):
        calls.append(self)
        if len(calls) > 1:
            attached.set()
        async for item in follow(self, after):
            yield item
    monkeypatch.setattr(agent.RunEvents, 'follow', counted)
    turn_id = str(uuid4())
    disconnect_turn(client, path, turn_id)

    current = client.get(path).json()
    assert current['activeTurnId'] == turn_id
    assert current['messages'][-1]['status'] == 'streaming'
    assert client.post(path + '/conversations', json={'id': str(uuid4())}).status_code == 409
    with ThreadPoolExecutor() as pool:
        pending = pool.submit(client.get, path + f'/turns/{turn_id}/events')
        try:
            assert attached.wait(5)
        finally:
            release.set()
        events = frames(pending.result(timeout=10))
    assert events[0]['type'] == 'start'
    assert next(event for event in events if event['type'] == 'sources')['sources'] == [source]
    assert [item['text'] for item in events if item['type'] == 'delta'] == ['断线前的回复', '，返回后完成']
    saved = events[-1]['conversation']['messages'][-1]
    assert saved['sources'] == [source]
    assert events[-1]['type'] == 'end' and events[-1]['error'] is None
    assert saved['status'] == 'complete' and saved['text'] == '断线前的回复，返回后完成'
    assert 'activeTurnId' not in client.get(path).json()
    assert client.get(path + f'/turns/{turn_id}/events').status_code == 404
    assert client.post(path + '/conversations', json={'id': str(uuid4())}).status_code == 200


def test_explicit_stop_after_disconnect_still_stops_the_run(assistant, monkeypatch):
    client, path, _ = assistant
    async def stream(self, run):
        yield {'type': 'delta', 'text': '断线前的回复'}
        await asyncio.Event().wait()
    monkeypatch.setattr(agent.AgentRuntimes, 'stream', stream)
    turn_id = str(uuid4())
    disconnect_turn(client, path, turn_id)
    assert client.get(path).json()['activeTurnId'] == turn_id
    assert client.post(path + f'/turns/{turn_id}/stop').status_code == 200
    current = client.get(path).json()
    assert 'activeTurnId' not in current
    assert current['messages'][-1]['status'] == 'stopped'
    assert current['messages'][-1]['text'] == '断线前的回复'
    assert client.post(path + '/conversations', json={'id': str(uuid4())}).status_code == 200


def disconnect_turn(client, path, turn_id):
    """Start a turn over raw ASGI and close the stream after its first delta."""
    async def disconnect():
        disconnected = asyncio.Event()
        body = json.dumps({'id': turn_id, 'runtime': 'default', 'text': '断线测试'}).encode()
        requested = False
        async def receive():
            nonlocal requested
            if not requested:
                requested = True
                return {'type': 'http.request', 'body': body, 'more_body': False}
            await disconnected.wait()
            return {'type': 'http.disconnect'}
        async def send_event(message):
            if message['type'] == 'http.response.body' and b'"type": "delta"' in message.get('body', b''):
                disconnected.set()
        url = path + '/turns'
        scope = {'type': 'http', 'asgi': {'version': '3.0', 'spec_version': '2.3'},
            'http_version': '1.1', 'scheme': 'http', 'method': 'POST', 'root_path': '',
            'path': url, 'raw_path': url.encode(), 'query_string': b'',
            'headers': [(key.lower().encode(), value.encode()) for key, value in client.headers.items()]
                + [(b'content-type', b'application/json'), (b'content-length', str(len(body)).encode())],
            'server': ('testserver', 80), 'client': ('testclient', 50000)}
        await asyncio.wait_for(client.app(scope, receive, send_event), 5)
        assert disconnected.is_set()
    client.portal.call(disconnect)


@pytest.mark.parametrize('runtime', ['default', 'opencode', 'codex', 'claude', 'jiuwenswarm', 'deepseek'])
@pytest.mark.parametrize('language, text', [('zh-CN', '你好'), ('en-US', 'hello')])
def test_plain_request_reaches_each_runtime_without_delivery_instructions(assistant, runtime, language, text):
    client, path, contexts = assistant
    conversation_id = client.get(path).json()['conversationId']
    response = client.post(path + '/turns', headers={'Accept-Language': language}, json={
        'id': str(uuid4()), 'runtime': runtime, 'conversationId': conversation_id, 'text': text,
    })
    assert frames(response)[-1]['error'] is None
    # Shared behavioral guidance belongs in the system instructions, not in the
    # user's request. A greeting must not acquire an invented delivery task.
    assert contexts[-1] == [{'role': 'user', 'content': text}]
    saved = client.get(path).json()['messages']
    assert saved[0]['text'] == text
    assert saved[-1]['status'] == 'complete'


def test_a_turn_writes_its_timing_beside_its_runtime_state(assistant, monkeypatch, tmp_path):
    client, path, _ = assistant
    async def stream(self, run):
        yield {'type': 'tool', 'id': 'cli:1', 'name': 'opendirector', 'status': 'running',
               'timing': {'spawn': 1.1}}
        yield {'type': 'tool', 'id': 'cli:1', 'name': 'opendirector', 'status': 'complete',
               'timing': {'spawn': 1.1, 'work': 0.2}}
        yield {'type': 'delta', 'text': '已导出。'}
    monkeypatch.setattr(agent.AgentRuntimes, 'stream', stream)
    conversation = client.get(path).json()['conversationId']
    turn = str(uuid4())
    response = client.post(path + '/turns', json={'id': turn, 'runtime': 'default',
        'conversationId': conversation, 'text': '导出视频'})
    assert response.status_code == 200, response.text
    assert frames(response)[-1]['error'] is None

    ledger = json.loads(next(tmp_path.glob(f'**/agent-runs/timing/{turn}.json')).read_text(encoding='utf-8'))
    assert ledger['summary']['calls'] == 1
    assert ledger['summary']['decomposed'] == 1
    assert ledger['summary']['spawnSeconds'] == 1.1
    assert ledger['calls'][0]['work'] == 0.2

    # Measurement stays out of the turn the user and the next run read back.
    saved = client.get(path).json()['messages'][-1]
    assert 'timing' not in json.dumps(saved['tools'])
    assert json.loads(next(tmp_path.glob('**/agent-runs/conversation.json')).read_text(encoding='utf-8'))['messages'][-1] == saved


@pytest.mark.parametrize('browser_state', ['closed', 'expired', 'edited'])
def test_background_turn_keeps_write_session_and_checks_revisions(assistant, monkeypatch, browser_state):
    client, path, _ = assistant
    root = path.removesuffix('/assistant')
    project_id = root.rsplit('/', 1)[1]
    browser_session = client.headers['X-OpenDirector-Session']
    spec_id = str(uuid4())
    created = client.post(root + '/commands', json={
        'type': 'generationSpec.create', 'projectId': project_id, 'commandId': str(uuid4()),
        'payload': {'spec': {'id': spec_id, 'projectId': project_id, 'kind': 'text', 'purpose': 'draft'}},
    }).json()
    assert created['status'] == 'applied', created
    monkeypatch.setattr(LocalProjects, 'LEASE_SECONDS', 1.5)
    assert client.post(root + '/open').status_code == 200
    release = threading.Event()
    results = {}

    def update_prompt(prompt):
        return {'type': 'generationSpec.setPrompt', 'payload': {'specId': spec_id, 'prompt': prompt},
                'expectedVersions': [{'objectType': 'generation_spec', 'id': spec_id, 'revision': 1}]}

    async def stream(self, run, gateway):
        results['session'] = run.session
        results['store'] = gateway.business.projects.local
        yield {'type': 'delta', 'text': 'Waiting for generation'}
        assert await asyncio.to_thread(release.wait, 10)
        results['prompt'] = (await gateway.call('save', 'execute_command', update_prompt('Agent draft'))).value
        results['asset'] = (await gateway.call('publish', 'execute_command', {
            'type': 'asset.writeText', 'payload': {'name': 'Result.md', 'text': 'Agent result'},
        })).value
        yield {'type': 'delta', 'text': 'Finished'}

    # The fixture normally doubles AgentRuntimes.stream. Restore the shared
    # gateway and double only the adapter's model output for this regression.
    monkeypatch.setattr(agent.AgentRuntimes, 'stream', runtime_stream)
    monkeypatch.setattr(NativeRuntime, 'stream', stream)
    turn_id = str(uuid4())
    disconnect_turn(client, path, turn_id)
    try:
        store = results['store']
        run_session = results['session']
        session_path = '/api/creation/sessions/'
        if browser_state != 'expired':
            assert client.delete(session_path + browser_session).status_code == 200
        # Wait past the original lease, so the test needs server renewal.
        time.sleep(store.LEASE_SECONDS + 0.05)
        assert client.post(path + f'/turns/{turn_id}/stop').status_code == 409
        if browser_state == 'closed':
            rename = {'type': 'project.rename', 'projectId': project_id, 'commandId': str(uuid4()),
                      'payload': {'name': 'Moved project'},
                      'expectedVersions': [{'objectType': 'project', 'id': project_id, 'revision': 1}]}
            assert client.post(root + '/commands', json=rename).status_code == 409
        if browser_state == 'edited':
            other_window = {'X-OpenDirector-Session': str(uuid4())}
            assert client.post(root + '/open', headers=other_window).status_code == 200
            receipt = client.post(root + '/commands', headers=other_window, json={
                **update_prompt('User draft'), 'projectId': project_id, 'commandId': str(uuid4()),
            }).json()
            assert receipt['status'] == 'applied', receipt
    finally:
        release.set()

    response = client.get(path + f'/turns/{turn_id}/events')
    if response.status_code == 200:
        assert frames(response)[-1]['error'] is None
    else:
        assert response.status_code == 404, response.text
    assert client.get(path).json()['messages'][-1]['status'] == 'complete'
    snapshot = client.get(root).json()
    spec = next(spec for spec in snapshot['generationSpecs'] if spec['id'] == spec_id)
    assert results['asset'].get('status') == 'applied', results['asset']
    assert any(asset['name'] == 'Result.md' for asset in snapshot['assets'])
    assert run_session != browser_session
    if browser_state == 'edited':
        assert results['prompt']['status'] == 'rejected'
        assert results['prompt']['issues'][0]['code'] == 'revision_conflict'
        assert spec['prompt'] == 'User draft'
    else:
        assert results['prompt']['status'] == 'applied'
        assert spec['prompt'] == 'Agent draft'
    with store.transaction() as db:
        assert db.execute('SELECT 1 FROM sessions WHERE id=?',
                          (store.agent_session_key(run_session),)).fetchone() is None
