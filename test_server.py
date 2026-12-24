import unittest
from unittest.mock import patch
import server
class Tests(unittest.TestCase):
    def setUp(self):server.CACHE.clear();server.REQUESTS.clear()
    def data(self,**kwargs):
        d={'processed_until':300,'tail_silence':True,'no_japanese_speech':False,'cues':[{'start':0,'end':4,'text':'今日はカフェです。','mm':'ဒီနေ့ ကဖေးမှာပါ။','ruby':[{'text':'今日','reading':'きょう'},{'text':'は','reading':''},{'text':'カフェ','reading':'かふぇ'},{'text':'です。','reading':''}]}]};d.update(kwargs);return d
    def test_ruby_context(self):
        c=server.clean_ai_cues(self.data(),300,600)[0];self.assertEqual(c['start'],300);self.assertEqual(c['ruby'][0]['reading'],'きょう');self.assertEqual(c['ruby'][2]['reading'],'')
    def test_ruby_mismatch(self):self.assertEqual(server.safe_ruby('今日',[{'text':'明日','reading':'あした'}]),[{'text':'今日','reading':''}])
    def test_partial(self):
        with self.assertRaises(ValueError):server.clean_ai_cues(self.data(processed_until=100))
    def test_tail(self):
        with self.assertRaises(ValueError):server.clean_ai_cues(self.data(tail_silence=False))
    def test_silence(self):self.assertEqual(server.clean_ai_cues(self.data(cues=[],no_japanese_speech=True)),[])
    def test_bad_translation(self):
        d=self.data();d['cues'][0]['mm']='ဒီနေ့…'
        with self.assertRaises(ValueError):server.clean_ai_cues(d)
    @patch.dict('os.environ',{'GEMINI_API_KEY':'fake'})
    def test_503_retry_not_cached(self):
        ok={'mode':'captions','cues':[],'segment_start':0,'segment_end':300}
        with patch.object(server,'ai_lesson',side_effect=[ValueError('Gemini HTTP 503'),ok]) as f:
            self.assertEqual(server.lesson('abcdefghijk')[0],503);self.assertEqual(server.lesson('abcdefghijk')[0],200);self.assertEqual(server.lesson('abcdefghijk')[0],200);self.assertEqual(f.call_count,2)
    @patch.dict('os.environ',{'GEMINI_API_KEY':'fake'})
    def test_quota(self):
        with patch.object(server,'ai_lesson',side_effect=ValueError('Gemini HTTP 429')):self.assertEqual(server.lesson('abcdefghijk')[0],429)
    def test_bounds(self):self.assertEqual(server.lesson('abcdefghijk',1800,2100)[0],400)
if __name__=='__main__':unittest.main()
