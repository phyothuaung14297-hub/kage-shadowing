import unittest, urllib.error
from unittest.mock import patch
import server
class Edges(unittest.TestCase):
 def setUp(self):server.CACHE.clear();server.REQUESTS.clear()
 def test_bad_id(self):
  for x in ('abc',None,123,'../abcde123'):self.assertEqual(server.lesson(x)[0],400)
 def test_bad_intervals(self):
  for a,b in ((0,0),(1,300),(-300,0),(1500,1801),(False,300),(0,301)):
   self.assertEqual(server.lesson('abcdefghijk',a,b)[0],400)
 def test_invalid_processed(self):
  for x in (True,301.1,100,float('nan')):
   with self.assertRaises(ValueError):server.clean_ai_cues({'processed_until':x,'no_japanese_speech':True,'cues':[]})
 def test_contradictory_silence(self):
  with self.assertRaises(ValueError):server.clean_ai_cues({'processed_until':300,'no_japanese_speech':True,'tail_silence':True,'cues':[{'start':0,'end':3,'text':'今日は。','mm':'ဒီနေ့ပါ။'}]})
 @patch.dict('os.environ',{'GEMINI_API_KEY':'fake'})
 def test_auth_failure(self):
  with patch.object(server,'ai_lesson',side_effect=ValueError('Gemini HTTP 403')) as f:
   for _ in range(2):
    code,d=server.lesson('abcdefghijk');self.assertEqual(code,403);self.assertFalse(d['retryable'])
   self.assertEqual(f.call_count,2)
 @patch.dict('os.environ',{'GEMINI_API_KEY':'fake'})
 def test_network_retry(self):
  with patch.object(server,'ai_lesson',side_effect=urllib.error.URLError('network')):
   code,d=server.lesson('abcdefghijk');self.assertEqual(code,503);self.assertTrue(d['retryable']);self.assertEqual(d['error'],'AI connection unavailable')
 @patch.dict('os.environ',{'GEMINI_API_KEY':'fake'})
 def test_six_segments_and_cached(self):
  def fake(v,a,b):return {'mode':'captions','segment_start':a,'segment_end':b,'cues':[]}
  with patch.object(server,'ai_lesson',side_effect=fake) as f:
   for _ in range(2):
    for a in range(0,1800,300):self.assertEqual(server.lesson('abcdefghijk',a,a+300)[0],200)
   self.assertEqual(f.call_count,6)
 def test_key_missing(self):
  with patch.dict('os.environ',{'GEMINI_API_KEY':''}):
   code,d=server.lesson('abcdefghijk');self.assertEqual(code,503);self.assertFalse(d['retryable'])
 def test_kanji_only(self):
  self.assertEqual(server.safe_ruby('カフェ',[{'text':'カフェ','reading':'かふぇ'}])[0]['reading'],'')
 @patch.dict('os.environ',{'GEMINI_API_KEY':'fake'})
 def test_quota_guard(self):
  import time
  server.REQUESTS.extend([time.monotonic()]*12)
  with patch.object(server.urllib.request,'urlopen') as f:
   code,d=server.lesson('abcdefghijk');self.assertEqual(code,429);f.assert_not_called()
if __name__=='__main__':unittest.main()
