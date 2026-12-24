import os,unittest
from types import SimpleNamespace
from unittest.mock import patch
import server
class Test(unittest.TestCase):
    def setUp(self):server.CACHE.clear()
    def test_default(self):
        with patch.dict(os.environ,{'ENABLE_NATIVE_CAPTIONS':'0'}):self.assertEqual(server.lesson('fNAmqQy9U8k')[1]['mode'],'clips')
    def test_bad_id(self):self.assertEqual(server.lesson('bad')[0],400)
    def test_failure(self):
        with patch.dict(os.environ,{'ENABLE_NATIVE_CAPTIONS':'1'}),patch('server.native',side_effect=RuntimeError('mock unavailable')):self.assertEqual(server.lesson('fNAmqQy9U8k')[1]['mode'],'clips')
    def test_success(self):
        with patch.dict(os.environ,{'ENABLE_NATIVE_CAPTIONS':'1'}),patch('server.native',return_value={'mode':'captions','cues':[{'start':0,'end':2,'text':'こんにちは。'}]}):self.assertEqual(server.lesson('fNAmqQy9U8k')[1]['mode'],'captions')
    def test_normalize(self):self.assertEqual(server.normalize([SimpleNamespace(start=0,duration=3,text='こんにちは。'),SimpleNamespace(start=2,duration=2,text='はい。')])[0]['end'],2)
if __name__=='__main__':unittest.main()
