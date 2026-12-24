from playwright.sync_api import sync_playwright
from pathlib import Path
import json
html=Path(__file__).with_name('index.html').read_text()
mock='''<script>
window.fakeStore=SEED;Object.defineProperty(window,'localStorage',{value:{getItem:k=>fakeStore[k]??null,setItem:(k,v)=>fakeStore[k]=v}});const st=window.setTimeout;window.setTimeout=(f,t,...a)=>st(f,t>=3500&&t<10000?40:t,...a);window.calls=[];window.fail=FAIL;
window.YT={Player:class{constructor(id,c){this.c=c;this.t=0;window.mockPlayer=this;setTimeout(()=>c.events.onReady(),0)}getDuration(){return 600}getCurrentTime(){return this.t}getVideoData(){return {title:'Fixture Japanese video'}}seekTo(t){this.t=t}playVideo(){this.c.events.onStateChange({data:1})}pauseVideo(){this.c.events.onStateChange({data:2})}setPlaybackRate(){}destroy(){}}};
window.fetch=async url=>{const q=new URL(url,'https://kage.test').searchParams,a=+q.get('start'),b=+q.get('end');calls.push(a);if(a===300&&fail)return {ok:false,status:503,json:async()=>({mode:'error',error:'Gemini HTTP 503',retryable:true})};return {ok:true,status:200,json:async()=>({mode:'captions',segment_start:a,segment_end:b,cues:[{start:a,end:a+4,text:'今日はカフェです。',mm:'ဒီနေ့ ကဖေးမှာပါ။',ruby:[{text:'今日',reading:'きょう'},{text:'はカフェです。',reading:''}]}]})}};
</script>'''

with sync_playwright() as pw:
 b=pw.chromium.launch(executable_path='/usr/bin/chromium',args=['--no-sandbox']);errors=[]
 def page(script,seed='{}'):
  p=b.new_page(viewport={'width':360,'height':780},is_mobile=True,has_touch=True);p.on('pageerror',lambda e:errors.append(str(e)));p.set_content(html.replace('<script>',script.replace('SEED',seed).replace('FAIL','false')+'<script>',1));p.locator('#url').fill('https://youtu.be/abcdefghijk');p.locator('#start').click();return p
 p=page(mock.replace('return 600','return 1800'));p.wait_for_function("document.querySelector('#message').textContent.includes('processing complete')");assert p.evaluate('calls')==list(range(0,1800,300));assert p.locator('.cue').count()==6;assert p.evaluate('document.documentElement.scrollWidth<=window.innerWidth');p.close()
 p=page(mock.replace("if(a===300&&fail)","if(a===300)").replace('status:503','status:429').replace('Gemini HTTP 503','Gemini HTTP 429'));p.locator('#retry').wait_for(state='visible');assert p.evaluate('calls')==[0,300];assert p.locator('.cue').count()==1;p.close()
 p=page(mock.replace('c.events.onReady()','c.events.onError({data:150})'));p.locator('#openYouTube').wait_for(state='visible');assert p.locator('#retry').is_visible();assert p.locator('#play').is_disabled();assert p.evaluate('calls')==[];p.close()
 p=page(mock, json.dumps({'kage-v5-library':json.dumps({'lessons':{'abcdefghijk':{'title':'bad','segments':{'0:300':{'cues':[None]}}}},'saved':{}})}));p.wait_for_function("document.querySelector('#message').textContent.includes('processing complete')");assert p.evaluate('calls')==[0,300];p.close()
 assert not errors,errors
 print('PASS: 30-minute six segments, 360px mobile width, quota stop, blocked embed, corrupt cache recovery; no uncaught browser exceptions');b.close()
