import io, json, sys, unittest, urllib.error
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import gateway
class FakeOpener:
    def __init__(self, value=None, error=None): self.value=value; self.error=error; self.request=None
    def open(self, request, timeout):
        self.request=request
        if self.error: raise self.error
        return io.BytesIO(json.dumps(self.value).encode())
class GatewayTests(unittest.TestCase):
    def test_isolated_environment(self):
        source={'ANTHROPIC_API_KEY':'old','ANTHROPIC_BASE_URL':'wrong','CLAUDE_CODE_USE_BEDROCK':'1','CLAUDE_CONFIG_DIR':'old','PATH':'keep'}
        env=gateway.child_env('test-key',Path('private'),source)
        self.assertNotIn('ANTHROPIC_API_KEY',env)
        self.assertNotIn('CLAUDE_CODE_USE_BEDROCK',env)
        self.assertEqual(env['ANTHROPIC_BASE_URL'], gateway.BASE)
        self.assertEqual(env['ANTHROPIC_AUTH_TOKEN'],'test-key')
        self.assertEqual(env['CLAUDE_CONFIG_DIR'],'private')
        self.assertEqual(source['ANTHROPIC_API_KEY'],'old')
        self.assertEqual(env['PATH'],'keep')
    def test_request(self):
        op=FakeOpener({'content':[{'type':'text','text':'OK'}],'usage':{'input_tokens':5,'output_tokens':1}})
        gateway.request_test('test-key',op)
        self.assertEqual(op.request.full_url,gateway.BASE+'/v1/messages')
        self.assertEqual(op.request.get_header('Authorization'),'Bearer test-key')
        self.assertEqual(json.loads(op.request.data)['max_tokens'],16)
    def test_http_error_no_secret(self):
        op=FakeOpener(error=urllib.error.HTTPError(gateway.BASE,401,'test-key',{},None))
        with self.assertRaisesRegex(RuntimeError,'HTTP 401') as exc:gateway.request_test('test-key',op)
        self.assertNotIn('test-key',str(exc.exception))
    def test_reject_empty(self):
        with self.assertRaises(ValueError):gateway.validate_key('')
        with self.assertRaises(ValueError):gateway.validate_key('hello\nworld')
    def test_no_redirect(self):
        self.assertIsNone(gateway.NoRedirect().redirect_request(None,None,302,'',{},'https://example.com'))
    def test_invalid_response(self):
        with self.assertRaises(RuntimeError):gateway.request_test('test-key',FakeOpener({'content':[]}))
if __name__=='__main__':unittest.main()
