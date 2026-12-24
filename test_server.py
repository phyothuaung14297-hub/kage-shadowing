import json, os, unittest
from unittest.mock import patch, MagicMock
import server
class Tests(unittest.TestCase):
    def setUp(self):
        server.REQUESTS.clear();server.CACHE.clear()
    def test_valid(self):
        a=server.clean_ai_cues({'cues':[{'start':0,'end':3,'text':'こんにちは。','mm':'မင်္ဂလာပါ။'}]});self.assertEqual(a[0]['end'],3)
    def test_overlap(self):
        a=server.clean_ai_cues({'cues':[{'start':0,'end':3,'text':'こんにちは。','mm':'မင်္ဂလာပါ။'},{'start':2,'end':4,'text':'ありがとう。','mm':'ကျေးဇူးတင်ပါတယ်။'}]});self.assertEqual(a[0]['end'],2)
    def test_reject_invalid(self):
        with self.assertRaises(ValueError):server.clean_ai_cues({'cues':[{'start':-1,'end':3,'text':'こんにちは','mm':'test'}]})
    def test_invalid_id(self):self.assertEqual(server.lesson('bad')[0],400)
    @patch.dict(os.environ,{'GEMINI_API_KEY':'test-only'})
    @patch('server.urllib.request.urlopen')
    def test_mock_api(self,op):
        response={'candidates':[{'finishReason':'STOP','content':{'parts':[{'text':json.dumps({'cues':[{'start':0,'end':3,'text':'こんにちは。','mm':'မင်္ဂလာပါ။'}]})}]}}]}
        op.return_value.__enter__.return_value=__import__('io').StringIO(json.dumps(response))
        status,lesson=server.lesson('abcdefghijk');self.assertEqual(status,200);self.assertEqual(lesson['source'],'gemini');req=op.call_args.args[0];self.assertEqual(json.loads(req.data)['contents'][0]['parts'][0]['fileData']['fileUri'],'https://www.youtube.com/watch?v=abcdefghijk')
        server.lesson('abcdefghijk');self.assertEqual(op.call_count,1)
    @patch.dict(os.environ,{'GEMINI_API_KEY':''})
    def test_missing_key(self):self.assertEqual(server.lesson('abcdefghijk')[1]['mode'],'error')
if __name__=='__main__':unittest.main()
