"""Negotiate the single first-frame multipart field for H3 services."""
import json
import re
from collections import OrderedDict


class FrameFieldRejected(Exception):
    pass


def check_frame_field(status, value, indexed):
    if status not in (400, 422) or not isinstance(value, dict):
        return
    sent, other = ('input_references', 'input_reference') if indexed else ('input_reference', 'input_references')
    if set(value) == {'detail'} and isinstance(value['detail'], list):
        errors = value['detail']
        if errors and all(isinstance(error, dict) and (
            (error.get('loc') == ['body', other] and error.get('type') in ('missing', 'value_error.missing'))
            or (error.get('loc') == ['body', sent] and error.get('type') in ('extra_forbidden', 'value_error.extra'))
        ) for error in errors):
            raise FrameFieldRejected
        return
    error = value['error'] if set(value) == {'error'} else value
    if not isinstance(error, dict) or error.keys() - {'message', 'type', 'param', 'code', 'detail'}:
        return
    if error.get('type') not in (None, 'invalid_request_error', 'validation_error', 'invalid_request'):
        return
    if (error.get('param'), error.get('code')) in (
            (sent, 'unsupported_parameter'), (sent, 'unknown_parameter'), (other, 'missing_required_parameter')):
        raise FrameFieldRejected
    if error.get('code') not in (None, 'invalid_request_error', 'invalid_request', 'validation_error'):
        return
    message = error.get('message', error.get('detail'))
    if not isinstance(message, str):
        return
    message = message.lower().strip().rstrip('.').replace("'", '').replace('"', '')
    if re.fullmatch(
        rf'(?:(?:unsupported|unknown|unexpected) (?:parameter|field):? {sent}|'
        rf'{sent} is (?:unsupported|not supported)|missing (?:required )?(?:parameter|field):? {other}|'
        rf'{other} is required)', message
    ):
        raise FrameFieldRejected


class FirstFrameUploads:
    def __init__(self):
        self.indexed = OrderedDict()

    async def submit(self, config, form, upload, send):
        key = (config.get('id'), config['url'], config['modelId'])
        indexed = key in self.indexed
        for attempt in range(2):
            data = form
            if indexed:
                extra = dict(json.loads(form['extra_params']), frame_indices=[0])
                data = dict(form, extra_params=json.dumps(extra))
            files = [('input_references' if indexed else 'input_reference', upload)]
            try:
                result = await send(data=data, files=files, on_rejection=(
                    None if attempt else lambda status, value: check_frame_field(status, value, indexed)))
            except FrameFieldRejected:
                indexed = not indexed
                continue
            if isinstance(result, dict) and isinstance(result.get('id'), str) and 0 < len(result['id']) <= 200:
                if indexed:
                    self.indexed[key] = True
                    if len(self.indexed) > 256:
                        self.indexed.popitem(last=False)
                else:
                    self.indexed.pop(key, None)
            return result
