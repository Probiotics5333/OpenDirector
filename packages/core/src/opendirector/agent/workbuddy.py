"""WorkBuddy's headless sign-in and terminal failure protocol."""
import asyncio
import json
import re
import shutil
import sys
from pathlib import Path

from opendirector.agent.process import terminate
from opendirector.domain.projects import ProjectError


INITIALIZE_TIMEOUT = 30
SETTING_SOURCES = 'user'
_HTTP_401 = re.compile(r'\b(?:http(?:/\d(?:\.\d)?)?\s+401|401\s+unauthorized)\b', re.I)
_LOGIN = re.compile(
    r'(?:error:\s*)?(?:authentication (?:required|failed)\b|(?:http(?:/\d\.\d)?\s+)?401\b|'
    r'unauthorized\b|auth(?:entication)?_(?:required|failed|error)\b|invalid_api_key\b|token_expired\b)', re.I)


def launcher(binary: str) -> list[str]:
    path = Path(binary)
    if sys.platform == 'win32' and path.suffix.lower() in {'.cmd', '.bat'}:
        entry = path.parent / 'node_modules/@tencent-ai/codebuddy-code/bin/codebuddy'
        node = shutil.which('node')
        if entry.is_file() and node:
            return [node, str(entry)]
    return [binary]


def auth_error(detail) -> bool:
    if isinstance(detail, dict):
        return any(auth_error(detail.get(key)) for key in
                   ('error', 'errors', 'errors_info', 'category', 'type', 'code', 'status',
                    'status_code', 'statusCode', 'message', 'result', 'details'))
    if isinstance(detail, list):
        return any(auth_error(item) for item in detail)
    if isinstance(detail, str):
        return bool(_LOGIN.match(detail.strip()) or _HTTP_401.search(detail))
    return detail == 401


def login_failure(event: dict) -> bool:
    kind = event.get('type')
    if kind == 'result' and not event.get('is_error'):
        return False
    if kind in {'result', 'error'}:
        return auth_error(event)
    return auth_error(event.get('error'))


def login_echo(text: str) -> bool:
    return bool(re.fullmatch(
        r'(?:error:\s*)?(?:authentication (?:required|failed)\. Please use /login command to sign in to your account'
        r'|(?:HTTP(?:/\d(?:\.\d)?)? )?401 Unauthorized)\.?', text.strip(), re.I))


def login_error() -> ProjectError:
    return ProjectError('WorkBuddy 未登录或凭据被拒绝。请在终端运行 codebuddy 并执行 /login，或检查 API 密钥。',
                        401, code='agent_cli_login')


def _account_status(result: dict) -> str:
    if 'account' not in result:
        return 'unknown'
    account = result['account']
    if account is None:
        return 'needs_login'
    if not isinstance(account, dict):
        return 'unknown'
    if account.get('loggedIn') is False or account.get('expired') is True:
        return 'needs_login'
    if any(isinstance(account.get(key), str) and account[key].strip() for key in ('uid', 'userId', 'email')):
        return 'ready'
    return 'unknown'


async def initialize(binary: str) -> tuple[str, list | None]:
    request = {'type': 'control_request', 'request_id': 'model-catalog', 'request': {'subtype': 'initialize'}}
    try:
        process = await asyncio.create_subprocess_exec(
            *launcher(binary), '-p', '--verbose', '--input-format', 'stream-json', '--output-format', 'stream-json',
            '--no-session-persistence', '--setting-sources', SETTING_SOURCES,
            '--strict-mcp-config', '--mcp-config', '{"mcpServers":{}}',
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE, start_new_session=True)
    except OSError:
        return 'unknown', None
    try:
        output, error = await asyncio.wait_for(process.communicate((json.dumps(request) + '\n').encode()), INITIALIZE_TIMEOUT)
    except (OSError, TimeoutError):
        return 'unknown', None
    finally:
        await terminate(process, group=True)

    if any(auth_error(line) for line in error.decode('utf-8', 'replace').splitlines()):
        return 'needs_login', None
    result = None
    for line in output.decode('utf-8', 'replace').splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            if not line.lstrip().startswith('"') and auth_error(line):
                return 'needs_login', None
            continue
        if not isinstance(event, dict):
            continue
        if login_failure(event):
            return 'needs_login', None
        response = event.get('response')
        if (event.get('type') == 'control_response' and isinstance(response, dict)
                and response.get('request_id') == request['request_id']):
            if response.get('subtype') != 'success':
                return ('needs_login' if auth_error(response) else 'unknown'), None
            result = response.get('response')
    if process.returncode or not isinstance(result, dict):
        return 'unknown', None
    return _account_status(result), result.get('models')
