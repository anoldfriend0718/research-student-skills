"""Offline invariants. Fake ACP never contacts a model or authentication service."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).parent))
import antigravity_ops as ops

FAKE = r'''
import json,sys
options=[{'id':'model','category':'model','currentValue':'default',
          'options':[{'value':'test-neon'}]},
         {'id':'effort','category':'thought_level','currentValue':'low',
          'options':[{'value':'low'},{'value':'high'}]}]
def send(v):
 print(json.dumps(v),flush=True)
for line in sys.stdin:
 m=json.loads(line)
 if 'method' not in m:continue
 name=m['method'];p=m['params'];result={}
 if name=='initialize':result={'agentInfo':{'name':'offline-fake','version':'test'}}
 elif name=='session/new':result={'sessionId':'session-test','configOptions':options}
 elif name=='session/set_config_option':
  for o in options:
   if o['id']==p['configId']:o['currentValue']=p['value']
  result={'configOptions':options}
 elif name=='session/prompt':
  if p['prompt'][0]['text']=='fail-after-send':
   send({'id':m['id'],'error':{'code':-32603,'message':'DO_NOT_LEAK_SECRET'}});continue
  send({'method':'session/request_permission','id':900,'params':{'sessionId':'session-test'}})
  answer=json.loads(sys.stdin.readline())
  assert answer['result']['outcome']['outcome']=='cancelled'
  send({'method':'fs/read_text_file','id':901,'params':{}})
  answer=json.loads(sys.stdin.readline())
  assert answer['error']['code']==-32601
  for chunk in ['FAKE_', 'ONLY_OK']:
   send({'method':'session/update','params':{'update':{
    'sessionUpdate':'agent_message_chunk','content':{'type':'text','text':chunk}}}})
  result={'stopReason':'end_turn'}
 send({'jsonrpc':'2.0','id':m['id'],'result':result})
'''


class OperationsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.fake = self.root / 'fake_acp.py'
        self.fake.write_text(FAKE, encoding='utf-8')
        self.token = self.root / 'token.json'
        self.token.write_text(json.dumps({'token_uri':'https://oauth2.googleapis.com/token',
            'client_id':'fixture', 'client_secret':'PRIVATE_FIXTURE_SECRET',
            'refresh_token':'PRIVATE_FIXTURE_REFRESH', 'project_id':'PRIVATE_FIXTURE_PROJECT'}))
        self.prompt = self.root / 'prompt.md'
        self.prompt.write_text('fake offline prompt', encoding='utf-8')
        self.cfg = {'schema':ops.SCHEMA,'transport':'local','proxy':'http://127.0.0.1:17998',
            'endpoint':ops.ENDPOINTS[0],'user_agent':'test-fixture',
            'credential_file':str(self.token),'profile':str(self.root),'harness':str(self.root),
            'requests_root':str(self.root/'requests'),'shared_lock':str(self.root/'worker.lock'),
            'runtimes':{'original':{'command':[sys.executable,str(self.fake)],
                'binary':str(self.fake),'sha256':ops.digest(self.fake),'client_name':'truthful-test'}}}
        self.env = mock.patch.dict(os.environ, {}, clear=False)
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.temp.cleanup()

    def args(self, action='run', model='test-neon'):
        return argparse.Namespace(action=action,runtime='original',model=model,effort='high',
            prompt_file=str(self.prompt),request_id='stable-task-1',rpc_timeout=5)

    def test_quota_precision_and_time(self):
        g=ops.quota_summary({'groups':[{'displayName':'group','private':'omit',
          'buckets':[{'window':'weekly','remainingFraction':0.7511823,
          'resetTime':'2026-11-29T04:27:13Z','access_token':'omit'}]}]})
        self.assertEqual(g[0]['buckets'][0]['remainingPercent'],75.1)
        self.assertEqual(g[0]['buckets'][0]['resetAtShanghai'],'2026-11-29T12:27:13+08:00')
        self.assertNotIn('access_token',json.dumps(g))
        self.assertNotIn('private',json.dumps(g))

    def test_missing_windows_not_invented(self):
        self.assertEqual(ops.quota_summary({'groups':[{'buckets':[]}]}),[{'buckets':[]}])

    def test_missing_quota_schema_is_not_success(self):
        for raw in ({}, {'quotaGroups':[{}]}, {'groups':[]}):
            with self.assertRaises(ops.OpsError):ops.quota_summary(raw)

    def test_models_whitelist(self):
        r=ops.model_summary({'models':{'m':{'displayName':'Model','client_secret':'secret',
                            'quotaInfo':{'remainingFraction':1,'accountId':'private'}}}})
        self.assertEqual(r['models'][0]['id'],'m')
        self.assertNotIn('secret',json.dumps(r))
        self.assertNotIn('accountId',json.dumps(r))

    def test_bad_proxy_refused(self):
        for proxy in ['http://example.com:9','socks5://127.0.0.1:9','http://u:p@127.0.0.1:9']:
            with self.assertRaises(ops.OpsError):ops.configure_network(dict(self.cfg,proxy=proxy))

    def test_environment_does_not_bypass_google(self):
        os.environ['NO_PROXY']='*'
        os.environ['OPENAI_API_KEY']='private'
        os.environ['GOOGLE_APPLICATION_CREDENTIALS']='private'
        ops.configure_network(self.cfg)
        env=ops.child_env(self.cfg)
        self.assertEqual(env['NO_PROXY'],'localhost,127.0.0.1,::1')
        self.assertEqual(env['HTTPS_PROXY'],self.cfg['proxy'])
        self.assertNotIn('OPENAI_API_KEY',env)
        self.assertNotIn('GOOGLE_APPLICATION_CREDENTIALS',env)

    def test_hash_drift_refused(self):
        self.fake.write_text('changed')
        with self.assertRaises(ops.OpsError):ops.runtime(self.cfg,'original')

    def test_query_never_persists_tokens(self):
        before=self.token.read_bytes()
        answers=[{'access_token':'PRIVATE_MEMORY_TOKEN'},
            {'groups':[{'displayName':'test','buckets':[]}]}]
        with mock.patch.object(ops,'http_json',side_effect=answers) as calls:
            r=ops.account_query(self.cfg,'quota')
        self.assertEqual(calls.call_count,2)
        self.assertEqual(self.token.read_bytes(),before)
        self.assertFalse(r['credentialFilesModified'])
        self.assertEqual(r['actualGenerationCalls'],0)
        self.assertNotIn('PRIVATE',json.dumps(r))
        self.assertEqual(sorted(p.name for p in self.root.iterdir()),['fake_acp.py','prompt.md','token.json'])

    def test_foreign_token_uri_refused(self):
        self.token.write_text(json.dumps({'token_uri':'https://evil.invalid/token'}))
        with mock.patch.object(ops,'http_json') as call:
            with self.assertRaises(ops.OpsError):ops.account_query(self.cfg,'quota')
            call.assert_not_called()

    def test_http_error_body_not_printed(self):
        import urllib.error
        opener=mock.Mock()
        opener.open.side_effect=urllib.error.HTTPError('https://example.invalid',401,
                                                       'PRIVATE_ERROR_BODY',{},None)
        with self.assertRaisesRegex(ops.OpsError,'^http: 401$'):
            ops.http_json(opener,'https://example.invalid',b'',{})

    def test_redirect_refused(self):
        with self.assertRaises(ops.OpsError):
            ops.NoRedirect().redirect_request(None,None,302,'',{},'https://evil.invalid')

    def test_route_cannot_send_local_prompt(self):
        with self.assertRaises(ops.OpsError):ops.delegated({'transport':'container'},self.args())

    @unittest.skipUnless(os.name=='posix','Native consumer only')
    def test_metadata_is_zero_generation(self):
        r=ops.native_request(self.cfg,self.args('acp-models'))
        self.assertTrue(r['ok'],r)
        self.assertEqual(r['actualGenerationCalls'],0)
        self.assertFalse((Path(r['requestDirectory'])/'call-started.json').exists())

    @unittest.skipUnless(os.name=='posix','Native consumer only')
    def test_ack_chunks_tool_denial_and_no_replay(self):
        r=ops.native_request(self.cfg,self.args())
        self.assertTrue(r['ok'],r)
        self.assertEqual(r['modelId'],'test-neon')
        self.assertEqual(Path(r['responseFile']).read_text(),'FAKE_ONLY_OK')
        self.assertTrue((Path(r['requestDirectory'])/'call-started.json').exists())
        with self.assertRaises(FileExistsError):ops.native_request(self.cfg,self.args())

    @unittest.skipUnless(os.name=='posix','Native consumer only')
    def test_unknown_generation_cannot_replay(self):
        self.prompt.write_text('fail-after-send')
        r=ops.native_request(self.cfg,self.args())
        self.assertFalse(r['ok'])
        self.assertEqual(r['generationState'],'submitted_or_unknown')
        self.assertEqual(r['actualGenerationCalls'],1)
        self.assertNotIn('DO_NOT_LEAK_SECRET',json.dumps(r))
        with self.assertRaises(FileExistsError):ops.native_request(self.cfg,self.args())

    @unittest.skipUnless(os.name=='posix','Native consumer only')
    def test_unavailable_model_never_sends(self):
        r=ops.native_request(self.cfg,self.args(model='unavailable'))
        self.assertFalse(r['ok'])
        self.assertEqual(r['actualGenerationCalls'],0)
        self.assertFalse((Path(r['requestDirectory'])/'call-started.json').exists())

    @unittest.skipUnless(os.name=='posix','Native consumer only')
    def test_busy_lock_never_reserves_request(self):
        with ops.worker_lock(self.cfg['shared_lock']):
            with self.assertRaises(ops.OpsError):ops.native_request(self.cfg,self.args())
        self.assertFalse((self.root/'requests/stable-task-1').exists())


if __name__=='__main__':unittest.main(verbosity=2)
