import unittest,os,json
from unittest.mock import patch
import server
class Tests(unittest.TestCase):
 def setUp(self):server.CACHE.clear();server.REQUESTS.clear()
 def test_intervals(self):
  for start,end in [(1,300),(1500,1801),(1800,1801),(0,301),(600,600)]: self.assertEqual(server.lesson('fNAmqQy9U8k',start,end)[0],400)
 def test_bad_id(self):self.assertEqual(server.lesson('bad',0,300)[0],400)
 def test_relative_time(self):
  c=server.clean_ai_cues({'cues':[{'start':3,'end':5,'text':'こんにちは。','mm':'မင်္ဂလာပါ။'}]},1500,1800)[0];self.assertEqual((c['start'],c['end']),(1503,1505))
 def test_no_bad_data(self):
  with self.assertRaises(ValueError):server.clean_ai_cues({'cues':[{'start':-2,'end':5,'text':'こんにちは。','mm':'မင်္ဂလာပါ။'}]},1500,1800)
 def test_missing_key(self):
  with patch.dict(os.environ,{'GEMINI_API_KEY':''}):self.assertEqual(server.lesson('fNAmqQy9U8k',0,300)[1]['mode'],'error')
 def test_six_chunks(self):
  class Resp:
   def __enter__(self):return self
   def __exit__(self,*args):pass
   def read(self):return json.dumps({'candidates':[{'finishReason':'STOP','content':{'parts':[{'text':json.dumps({'cues':[{'start':1,'end':3,'text':'こんにちは。','mm':'မင်္ဂလာပါ။'}]})}]}}]}).encode()
  with patch.dict(os.environ,{'GEMINI_API_KEY':'fake-test-key'}),patch('server.urllib.request.urlopen',return_value=Resp()) as mock:
   for start in range(0,1800,300):
    status,res=server.lesson('fNAmqQy9U8k',start,start+300);self.assertEqual(status,200);self.assertEqual(res['cues'][0]['start'],start+1);self.assertEqual(res['segment_end'],start+300)
    req=mock.call_args.args[0];data=json.loads(req.data);self.assertEqual(data['contents'][0]['parts'][0]['videoMetadata']['startOffset'],str(start)+'s')
   self.assertEqual(mock.call_count,6);server.lesson('fNAmqQy9U8k',0,300);self.assertEqual(mock.call_count,6)
if __name__=='__main__':unittest.main()
