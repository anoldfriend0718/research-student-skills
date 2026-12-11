#!/usr/bin/env python3
"""Antigravity account queries and one-shot, tool-free ACP. Python 3.6+."""
import argparse
import contextlib
import datetime
import hashlib
import json
import os
from pathlib import Path
import queue
import re
import shlex
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

SCHEMA = 'antigravity-ops-v1'
READ_ACTIONS = ('status', 'quota', 'models', 'acp-models')
ENDPOINTS = ('https://daily-cloudcode-pa.googleapis.com',
             'https://cloudcode-pa.googleapis.com')


class OpsError(Exception):
    """Errors contain a safe category, never OAuth response bodies or headers."""


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def digest(path):
    h = hashlib.sha256()
    with open(str(path), 'rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def private_json(path, value, exclusive=False):
    with open(str(path), 'x' if exclusive else 'w', encoding='utf-8') as f:
        if os.name != 'nt':
            os.fchmod(f.fileno(), 0o600)
        json.dump(value, f, ensure_ascii=False, indent=2)
        f.flush()
        os.fsync(f.fileno())


def configure_network(cfg):
    p = urllib.parse.urlparse(cfg['proxy'])
    if (p.scheme != 'http' or p.hostname not in ('localhost', '127.0.0.1', '::1')
            or not p.port or p.username or p.password or p.path not in ('', '/')
            or p.query or p.fragment):
        raise OpsError('configuration: require an existing loopback HTTP proxy')
    for key in ('HTTP_PROXY', 'HTTPS_PROXY', 'ALL_PROXY',
                'http_proxy', 'https_proxy', 'all_proxy'):
        os.environ[key] = cfg['proxy']
    for key in ('NO_PROXY', 'no_proxy'):
        os.environ[key] = 'localhost,127.0.0.1,::1'


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise OpsError('network: redirect refused')


def http_json(opener, url, body, headers):
    req = urllib.request.Request(url, data=body, headers=headers, method='POST')
    try:
        with opener.open(req, timeout=35) as reply:
            return json.load(reply)
    except urllib.error.HTTPError as exc:
        raise OpsError('http: {}'.format(exc.code))
    except (urllib.error.URLError, OSError):
        raise OpsError('network: TLS/proxy/connection failure')
    except (ValueError, UnicodeError):
        raise OpsError('response: invalid JSON')


def pick(value, keys):
    return {k: value[k] for k in keys if k in value}


def quota_summary(raw):
    source = raw.get('groups')
    if not isinstance(source, list) or not source:
        raise OpsError('response: quota groups absent; do not infer a balance')
    groups = []
    for group in source:
        item = pick(group, ('displayName', 'description'))
        item['buckets'] = []
        for bucket in group.get('buckets', []):
            b = pick(bucket, ('displayName', 'window', 'remainingFraction',
                              'remainingAmount', 'resetTime', 'disabled'))
            fraction = b.get('remainingFraction')
            if isinstance(fraction, (int, float)) and not isinstance(fraction, bool):
                b['remainingPercent'] = round(fraction * 100, 1)
            stamp = b.get('resetTime')
            if stamp:
                try:
                    dt = datetime.datetime.strptime(stamp.split('.')[0].rstrip('Z'), '%Y-%m-%dT%H:%M:%S')
                    if not stamp.endswith('Z'):
                        raise ValueError('unsupported timestamp')
                    b['resetAtShanghai'] = dt.replace(tzinfo=datetime.timezone.utc).astimezone(
                        datetime.timezone(datetime.timedelta(hours=8))).isoformat()
                except ValueError:
                    b['resetTimeParseStatus'] = 'unparsed; original retained'
            item['buckets'].append(b)
        groups.append(item)
    return groups


def model_summary(raw):
    fields = ('displayName', 'thinkingLevel', 'supportsThinking', 'supportsImages',
              'maxTokens', 'maxOutputTokens', 'recommended', 'supportedThinkingLevels')
    out = {}
    for key in ('models', 'groupedModels'):
        source = raw.get(key, {})
        if not isinstance(source, dict):
            raise OpsError('response: unexpected model catalog schema')
        out[key] = []
        for ident, metadata in sorted(source.items()):
            m = dict(pick(metadata, fields), id=ident)
            if isinstance(metadata.get('quotaInfo'), dict):
                m['quotaInfo'] = pick(metadata['quotaInfo'], ('remainingFraction', 'resetTime'))
            out[key].append(m)
    return out


def account_query(cfg, action):
    configure_network(cfg)
    endpoint = cfg['endpoint'].rstrip('/')
    if endpoint not in ENDPOINTS:
        raise OpsError('configuration: endpoint has not been approved')
    credential = Path(cfg['credential_file'])
    before = digest(credential)
    info = json.loads(credential.read_text(encoding='utf-8'))
    token_uri = info['token_uri']
    parsed = urllib.parse.urlparse(token_uri)
    if (parsed.scheme != 'https' or parsed.hostname not in ('oauth2.googleapis.com', 'accounts.google.com')
            or parsed.username or parsed.password or parsed.port not in (None, 443)
            or parsed.query or parsed.fragment):
        raise OpsError('configuration: unexpected OAuth token URI')
    opener = urllib.request.build_opener(
        NoRedirect(), urllib.request.ProxyHandler({'http': cfg['proxy'], 'https': cfg['proxy']}))
    form = urllib.parse.urlencode({
        'grant_type': 'refresh_token', 'client_id': info['client_id'],
        'client_secret': info['client_secret'], 'refresh_token': info['refresh_token']}).encode('ascii')
    auth = http_json(opener, token_uri, form, {'Content-Type': 'application/x-www-form-urlencoded'})
    if not auth.get('access_token'):
        raise OpsError('authentication: refresh did not return an access token')
    method = 'retrieveUserQuotaSummary' if action == 'quota' else 'fetchAvailableModels'
    raw = http_json(opener, endpoint + '/v1internal:' + method,
                    json.dumps({'project': info['project_id']}).encode('utf-8'),
                    {'Authorization': 'Bearer ' + auth['access_token'],
                     'Content-Type': 'application/json', 'User-Agent': cfg['user_agent']})
    result = {'ok': True, 'queriedAtUtc': now(), 'actualGenerationCalls': 0,
              'credentialFilesModified': before != digest(credential)}
    if action == 'quota':
        result['quotaGroups'] = quota_summary(raw)
    else:
        result.update(model_summary(raw))
    if result['credentialFilesModified']:
        raise OpsError('credential: file changed concurrently; inspect before continuing')
    return result


def runtime(cfg, name):
    r = cfg['runtimes'][name]
    if not isinstance(r['command'], list) or not r['command']:
        raise OpsError('configuration: runtime command must be argv')
    if digest(r['binary']) != r['sha256']:
        raise OpsError('runtime: executable SHA mismatch; do not refresh baseline blindly')
    return r


def status(cfg):
    result = {'ok': True, 'checkedAtUtc': now(), 'actualGenerationCalls': 0,
              'credentialFileExists': Path(cfg['credential_file']).is_file(),
              'proxyConfigured': cfg['proxy'], 'endpoint': cfg['endpoint'], 'runtimes': {}}
    for name, r in cfg['runtimes'].items():
        exists = Path(r['binary']).is_file()
        matched = exists and digest(r['binary']) == r['sha256']
        result['runtimes'][name] = {'exists': exists, 'sha256Matches': matched,
                                   'clientName': r['client_name']}
        result['ok'] = result['ok'] and matched
    result['ok'] = result['ok'] and result['credentialFileExists']
    result['note'] = 'File/config check only; not an authentication or egress health test'
    return result


def child_env(cfg):
    env = os.environ.copy()
    for key in list(env):
        if key.startswith(('OMB_', 'OGB_')) or any(s in key.upper() for s in (
                'API_KEY', 'BEARER', 'SECRET', 'PASSWORD', 'ACCESS_TOKEN', 'REFRESH_TOKEN')):
            env.pop(key, None)
    for key in ('GOOGLE_APPLICATION_CREDENTIALS', 'GOOGLE_CLOUD_PROJECT', 'GOOGLE_CLOUD_LOCATION',
                'GOOGLE_CLOUD_QUOTA_PROJECT', 'GOOGLE_GENAI_USE_VERTEXAI', 'GCLOUD_PROJECT',
                'CLOUDSDK_CORE_PROJECT', 'AGY_ACP_CCPA_PROJECT', 'AGY_ACP_DEFAULT_MODEL'):
        env.pop(key, None)
    env.update({'GEMINI_HOME': cfg['profile'], 'AGY_ACP_FORCE_FILE_STORAGE': '1',
                'ANTIGRAVITY_HARNESS_PATH': cfg['harness'], 'BROWSER': '/usr/bin/false',
                'PYTHONUNBUFFERED': '1', 'ELECTRON_RUN_AS_NODE': '1',
                'GODEBUG': 'http2client=0', 'NODE_USE_ENV_PROXY': '1'})
    return env


@contextlib.contextmanager
def worker_lock(path):
    if os.name != 'posix':
        raise OpsError('runtime: native requests require verified Linux consumer')
    import fcntl
    # Require the existing lock parent; never create a parallel lock namespace.
    with open(path, 'a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise OpsError('runtime: shared worker busy; do not clear lock')
        try:
            yield
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


class ACP:
    def __init__(self, command, cwd, env, event_path, timeout):
        self.proc = subprocess.Popen(command, cwd=str(cwd), env=env,
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE, universal_newlines=True,
                                     encoding='utf-8', bufsize=1)
        self.timeout, self.next_id, self.events = timeout, 0, event_path
        self.inbox = queue.Queue()
        self.read_thread = threading.Thread(target=self._read, daemon=True)
        self.stderr_thread = threading.Thread(target=self._drain_stderr, daemon=True)
        self.read_thread.start()
        self.stderr_thread.start()

    def _read(self):
        for line in self.proc.stdout:
            try:
                self.inbox.put(json.loads(line))
            except ValueError:
                continue
        self.inbox.put(None)

    def _drain_stderr(self):
        # Drain without retaining vendor stderr, which can contain credentials.
        while self.proc.stderr.read(4096):
            pass

    def send(self, value):
        self.proc.stdin.write(json.dumps(value, ensure_ascii=False) + '\n')
        self.proc.stdin.flush()

    def record(self, value):
        with open(str(self.events), 'a', encoding='utf-8') as f:
            if os.name != 'nt':
                os.fchmod(f.fileno(), 0o600)
            f.write(json.dumps(value, ensure_ascii=False) + '\n')

    def call(self, method, params):
        self.next_id += 1
        ident = self.next_id
        self.send({'jsonrpc': '2.0', 'id': ident, 'method': method, 'params': params})
        deadline = time.monotonic() + self.timeout
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise OpsError('rpc: timeout at ' + method)
            try:
                msg = self.inbox.get(timeout=remaining)
            except queue.Empty:
                raise OpsError('rpc: timeout at ' + method)
            if msg is None:
                raise OpsError('rpc: process exited at ' + method)
            if msg.get('id') == ident and 'method' not in msg:
                if 'error' in msg:
                    self.record({'rpcMethod': method, 'errorCode': msg['error'].get('code')})
                    raise OpsError('rpc: error at {} code {}'.format(method, msg['error'].get('code')))
                return msg.get('result', {})
            if 'id' in msg and 'method' in msg:
                if msg['method'] == 'session/request_permission':
                    self.send({'jsonrpc': '2.0', 'id': msg['id'],
                               'result': {'outcome': {'outcome': 'cancelled'}}})
                else:
                    self.send({'jsonrpc': '2.0', 'id': msg['id'],
                               'error': {'code': -32601, 'message': 'Client tools disabled'}})
            elif msg.get('method') == 'session/update':
                update = msg.get('params', {}).get('update', {})
                kind = update.get('sessionUpdate')
                if kind in ('agent_message_chunk', 'usage_update'):
                    self.record({'update': update})

    def close(self):
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
        self.read_thread.join(timeout=3)
        self.stderr_thread.join(timeout=3)
        for stream in (self.proc.stdin, self.proc.stdout, self.proc.stderr):
            stream.close()


def option(options, category):
    found = [o for o in options if o.get('category') == category]
    if len(found) != 1:
        raise OpsError('model: selector missing or ambiguous: ' + category)
    return found[0]


def choose(client, sid, options, category, value):
    selector = option(options, category)
    if value not in [o.get('value') for o in selector.get('options', [])]:
        raise OpsError('model: requested {} unavailable'.format(category))
    result = client.call('session/set_config_option', {
        'sessionId': sid, 'configId': selector['id'], 'value': value})
    acknowledged = result.get('configOptions', [])
    if option(acknowledged, category).get('currentValue') != value:
        raise OpsError('model: selection was not acknowledged: ' + category)
    return acknowledged


def native_request(cfg, args):
    configure_network(cfg)
    r = runtime(cfg, args.runtime)
    if args.action == 'run' and not re.fullmatch(r'[A-Za-z0-9_-]{1,80}', args.request_id):
        raise OpsError('request: invalid stable request-id')
    if args.rpc_timeout <= 0:
        raise OpsError('request: timeout must be positive')
    root = Path(cfg['requests_root'])
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    # Metadata checks also retain their own non-generation diagnostic receipts.
    ident = args.request_id if args.action == 'run' else 'catalog-{}-{}'.format(
        int(time.time() * 1000), os.getpid())
    folder = root / ident
    with worker_lock(cfg['shared_lock']):
        folder.mkdir(mode=0o700)  # Exclusive. Existing requests are never replayed.
        if os.name != 'nt':
            os.chmod(str(folder), 0o700)
        state = {'ok': False, 'requestId': ident, 'requestDirectory': str(folder),
                 'startedAtUtc': now(), 'actualGenerationCalls': 0, 'generationState': 'not_sent'}
        client = None
        try:
            if args.action == 'run':
                prompt = Path(args.prompt_file).read_text(encoding='utf-8-sig')
                if not prompt.strip():
                    raise OpsError('request: empty prompt')
                frozen = folder / 'input.md'
                frozen.write_text(prompt, encoding='utf-8')
                os.chmod(str(frozen), 0o600)
                state['inputSha256'] = digest(frozen)
            client = ACP(r['command'], folder, child_env(cfg), folder / 'events.jsonl', args.rpc_timeout)
            state['nativePid'] = client.proc.pid
            init = client.call('initialize', {'protocolVersion': 1,
                'clientCapabilities': {'fs': {'readTextFile': False, 'writeTextFile': False}, 'terminal': False},
                'clientInfo': {'name': r['client_name'], 'version': '1.0.0'}})
            state['agentInfo'] = init.get('agentInfo')
            client.call('authenticate', {'methodId': 'oauth-personal'})
            session = client.call('session/new', {'cwd': str(folder), 'mcpServers': []})
            options = session.get('configOptions', [])
            if args.action == 'acp-models':
                # Include only model/reasoning selectors, no arbitrary vendor metadata.
                state['configOptions'] = [pick(o, ('id', 'category', 'currentValue', 'options'))
                                          for o in options if o.get('category') in ('model', 'thought_level')]
                state['ok'] = True
            else:
                sid = session['sessionId']
                options = choose(client, sid, options, 'model', args.model)
                options = choose(client, sid, options, 'thought_level', args.effort)
                if option(options, 'model').get('currentValue') != args.model:
                    raise OpsError('model: model changed while selecting reasoning effort')
                state['modelId'], state['effort'] = args.model, args.effort
                state['selectionAck'] = [o for o in options if o.get('category') in ('model', 'thought_level')]
                private_json(folder / 'selection-ack.json', state['selectionAck'], exclusive=True)
                private_json(folder / 'call-started.json', {
                    'atUtc': now(), 'inputSha256': state['inputSha256'],
                    'modelId': args.model, 'effort': args.effort}, exclusive=True)
                state['actualGenerationCalls'] = 1
                state['generationState'] = 'submitted_or_unknown'
                private_json(folder / 'result.json', state)
                reply = client.call('session/prompt', {'sessionId': sid,
                                    'prompt': [{'type': 'text', 'text': prompt}]})
                state['stopReason'] = reply.get('stopReason')
                state['generationState'] = 'native_turn_finished'
                state['ok'] = reply.get('stopReason') == 'end_turn'
                chunks = []
                events = folder / 'events.jsonl'
                if events.exists():
                    for line in events.read_text(encoding='utf-8').splitlines():
                        u = json.loads(line).get('update', {})
                        c = u.get('content', {})
                        if u.get('sessionUpdate') == 'agent_message_chunk' and c.get('type') == 'text':
                            chunks.append(c.get('text', ''))
                response = folder / 'response.txt'
                response.write_text(''.join(chunks), encoding='utf-8')
                os.chmod(str(response), 0o600)
                state['responseFile'] = str(response)
        except OpsError as exc:
            state['error'] = str(exc)
        except Exception as exc:
            state['error'] = 'local: ' + type(exc).__name__
        finally:
            if client is not None:
                client.close()
            state['finishedAtUtc'] = now()
            private_json(folder / 'result.json', state)
        return state


def delegated(cfg, args):
    if args.action not in READ_ACTIONS:
        raise OpsError('routing: generation requires verified inputs on the actual consumer')
    tail = [cfg['remote_python'], cfg['remote_script'], '--config', cfg['remote_config'], args.action]
    if args.action == 'acp-models':
        tail += ['--runtime', args.runtime, '--rpc-timeout', str(args.rpc_timeout)]
    command = ['podman', 'exec', '-i', cfg['container']] + tail
    if cfg['transport'] == 'ssh-container':
        alias = cfg['ssh_alias']
        if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*', alias):
            raise OpsError('routing: invalid SSH alias')
        command = ['ssh', '-T', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=10', alias,
                   ' '.join(shlex.quote(s) for s in command)]
    proc = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          universal_newlines=True, encoding='utf-8')
    try:
        result = json.loads(proc.stdout)
    except ValueError:
        raise OpsError('routing: remote query failed; inspect SSH/container access separately')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', default=os.environ.get('ANTIGRAVITY_OPS_CONFIG',
                        str(Path.home() / '.config/antigravity-operations/runtime.json')))
    parser.add_argument('action', choices=READ_ACTIONS + ('run',))
    parser.add_argument('--runtime', choices=('original', 'claude'), default='original')
    parser.add_argument('--model')
    parser.add_argument('--effort')
    parser.add_argument('--prompt-file')
    parser.add_argument('--request-id')
    parser.add_argument('--rpc-timeout', type=float, default=180)
    args = parser.parse_args()
    if args.action == 'run' and not all((args.model, args.effort, args.prompt_file, args.request_id)):
        parser.error('run requires --model, --effort, --prompt-file and stable --request-id')
    try:
        cfg = json.loads(Path(args.config).read_text(encoding='utf-8-sig'))
        if cfg['schema'] != SCHEMA:
            raise OpsError('configuration: unsupported schema')
        transport = cfg.get('transport')
        if transport in ('container', 'ssh-container'):
            result = delegated(cfg, args)
        elif transport == 'local':
            if args.action == 'status':
                result = status(cfg)
            elif args.action in ('quota', 'models'):
                result = account_query(cfg, args.action)
            else:
                result = native_request(cfg, args)
        else:
            raise OpsError('configuration: unsupported transport')
    except OpsError as exc:
        result = {'ok': False, 'error': str(exc)}
    except Exception as exc:
        result = {'ok': False, 'error': 'local: ' + type(exc).__name__}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get('ok') else 1


if __name__ == '__main__':
    sys.exit(main())
