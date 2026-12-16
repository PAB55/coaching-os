'use strict';
const {test}=require('node:test'), assert=require('node:assert/strict'), vm=require('node:vm'), fs=require('node:fs'), path=require('node:path');
const source=fs.readFileSync(process.env.COACH_VOICE_SCRIPT||path.join(__dirname,'../static/voice.js'),'utf8');
function element(){return {listeners:{},disabled:false,checked:false,open:true,textContent:'',value:'',addEventListener(k,f){this.listeners[k]=f;},fire(k){this.listeners[k]?.();}};}
function fixture({secure=true,recognition=true,local=true}={}){
 const controls=element(),status=element(),dict=element(),stop=element(),speak=element(),consent=element(),textarea=element(),form=element(),doc=element(),win=element();textarea.form=form;doc.hidden=false;
 const ids={'voice-controls':controls,'voice-status':status,'voice-dictate':dict,'voice-stop':stop,'voice-speak':speak,'voice-consent':consent};
 const runs=[],spoken=[];let cancels=0;
 class Recognition{constructor(){runs.push(this);}start(){}abort(){this.aborted=true;this.onend?.();}}
 class Utterance{constructor(text){this.text=text;}}
 Object.assign(win,{isSecureContext:secure,SpeechRecognition:recognition?Recognition:undefined,SpeechSynthesisUtterance:Utterance,speechSynthesis:{getVoices:()=>[{localService:false,lang:'en-US'},...(local?[{localService:true,lang:'en-US'}]:[])],speak(u){spoken.push(u);},cancel(){cancels++;}}});
 Object.assign(doc,{querySelector:()=>textarea,getElementById:id=>ids[id],querySelectorAll:()=>[{textContent:'Reviewed synthetic response.'}]});
 vm.runInNewContext(source,{window:win,document:doc});
 const enable=()=>{consent.checked=true;consent.fire('change');};
 const result=(r,text,final=true)=>{const item=[{transcript:text}];item.isFinal=final;r.onresult({results:[item],resultIndex:0});};
 return {controls,status,dict,stop,speak,consent,textarea,form,doc,win,runs,spoken,enable,result,get cancels(){return cancels;}};
}
test('requires consent and secure browser',()=>{const f=fixture();assert.equal(f.dict.disabled,true);f.dict.fire('click');assert.equal(f.runs.length,0);f.enable();assert.equal(f.dict.disabled,false);for(const opts of [{secure:false},{recognition:false}]){const g=fixture(opts);g.enable();g.dict.fire('click');assert.equal(g.runs.length,0);assert.equal(g.dict.disabled,true);}});
test('final transcript appends to draft, no interim or automatic submit',()=>{const f=fixture();f.textarea.value='Existing draft';f.enable();f.dict.fire('click');const r=f.runs[0];f.result(r,'interim',false);assert.equal(f.textarea.value,'Existing draft');f.result(r,'new text');assert.equal(f.textarea.value,'Existing draft new text');r.onend();assert.equal(f.dict.disabled,false);assert.match(f.status.textContent,/Review and edit/);});
test('message cap preserves existing draft',()=>{const f=fixture();f.textarea.value='x'.repeat(1198);f.enable();f.dict.fire('click');f.result(f.runs[0],'abcdef');assert.equal(f.textarea.value,'x'.repeat(1198)+' a');assert.match(f.status.textContent,/limit reached/);});
test('stop ignores late callbacks and permits another attempt',()=>{const f=fixture();f.enable();f.dict.fire('click');const old=f.runs[0];f.stop.fire('click');f.result(old,'late');assert.equal(f.textarea.value,'');f.dict.fire('click');old.onend();assert.equal(f.dict.disabled,true);f.result(f.runs[1],'fresh');assert.equal(f.textarea.value,'fresh');});
test('consent withdrawal and background stop and discard late speech',()=>{for(const action of ['withdraw','hide','pagehide','close','submit']){const f=fixture();f.enable();f.dict.fire('click');const r=f.runs[0];if(action==='withdraw'){f.consent.checked=false;f.consent.fire('change');}else if(action==='hide'){f.doc.hidden=true;f.doc.fire('visibilitychange');assert.equal(f.consent.checked,false);}else if(action==='pagehide'){f.win.fire('pagehide');assert.equal(f.consent.checked,false);}else if(action==='close'){f.controls.open=false;f.controls.fire('toggle');}else f.form.fire('submit');assert.equal(r.aborted,true);f.result(r,'late');assert.equal(f.textarea.value,'');}});
test('recognition error releases state',()=>{const f=fixture();f.enable();f.dict.fire('click');f.runs[0].onerror();assert.equal(f.dict.disabled,false);assert.match(f.status.textContent,/unavailable/);});
test('playback is local-only and mutually exclusive',()=>{const f=fixture();f.enable();f.speak.fire('click');assert.equal(f.spoken[0].voice.localService,true);assert.equal(f.dict.disabled,true);f.dict.fire('click');assert.equal(f.runs.length,0);f.spoken[0].onend();assert.equal(f.dict.disabled,false);f.dict.fire('click');f.speak.fire('click');assert.equal(f.spoken.length,1);f.stop.fire('click');f.speak.fire('click');f.stop.fire('click');assert.equal(f.cancels,1);f.spoken[1].onend();assert.equal(f.status.textContent,'Voice stopped.');});
test('no local voice falls back to text',()=>{const f=fixture({local:false});f.speak.fire('click');assert.equal(f.spoken.length,0);assert.match(f.status.textContent,/No device-local/);});
