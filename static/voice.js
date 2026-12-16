'use strict';
(()=>{
 const textarea=document.querySelector('textarea[name="message"]'), controls=document.getElementById('voice-controls');
 if(!controls||!textarea)return;
 const status=document.getElementById('voice-status'), dict=document.getElementById('voice-dictate'), stop=document.getElementById('voice-stop'), speak=document.getElementById('voice-speak'), consent=document.getElementById('voice-consent');
 const Recognition=window.SpeechRecognition||window.webkitSpeechRecognition, synthesis=window.speechSynthesis;
 const reply=Array.from(document.querySelectorAll('.companion-reply p')).pop();
 let recognition=null, utterance=null;
 const supported=!!Recognition&&window.isSecureContext===true;
 function update(){dict.disabled=!supported||!consent.checked||!!recognition||!!utterance;speak.disabled=!reply||!synthesis||!window.SpeechSynthesisUtterance||!!recognition||!!utterance;stop.disabled=!recognition&&!utterance;}
 function halt(message){const r=recognition,u=utterance;recognition=null;utterance=null;if(r){try{r.abort();}catch{}}if(u&&synthesis){try{synthesis.cancel();}catch{}}update();if(message)status.textContent=message;}
 function finishRecognition(r,message){if(recognition!==r)return;recognition=null;update();if(message)status.textContent=message;}
 function finishPlayback(u,message){if(utterance!==u)return;utterance=null;update();status.textContent=message;}
 consent.checked=false;
 if(!supported)status.textContent='Dictation needs a secure page and browser support. Typing still works.';
 update();
 consent.addEventListener('change',()=>{if(!consent.checked)halt('Voice stopped. Dictation permission is off for this page.');else update();});
 dict.addEventListener('click',()=>{
  if(!supported||!consent.checked||recognition||utterance||document.hidden)return;
  let r;
  try{
   r=new Recognition();recognition=r;r.lang='en-US';r.interimResults=false;r.continuous=false;update();status.textContent='Listening for synthetic demo text…';
   r.onresult=e=>{if(recognition!==r||!consent.checked||document.hidden)return;const words=Array.from(e.results).slice(e.resultIndex||0).filter(x=>x.isFinal).map(x=>x[0].transcript).join(' ').trim();if(!words)return;const draft=textarea.value,separator=draft&&!/\s$/.test(draft)?' ':'';const remaining=Math.max(0,1200-draft.length-separator.length);if(remaining)textarea.value=draft+separator+words.slice(0,remaining);status.textContent=words.length>remaining?'Message limit reached. Review and edit the draft before sending.':'Review and edit the transcript before choosing Send.';};
   r.onerror=()=>{if(recognition===r){halt('Dictation unavailable. Please type instead.');}};
   r.onend=()=>finishRecognition(r,status.textContent.startsWith('Listening')?'Listening ended. Review your draft.':null);
   r.start();
  }catch{if(recognition===r)halt('Microphone unavailable. Please type instead.');else{update();status.textContent='Microphone unavailable. Please type instead.';}}
 });
 speak.addEventListener('click',()=>{
  if(!reply||!synthesis||!window.SpeechSynthesisUtterance||recognition||utterance||document.hidden)return;
  try{
   const voice=synthesis.getVoices().find(v=>v.localService===true&&typeof v.lang==='string'&&/^en(?:-|$)/i.test(v.lang));
   if(!voice){status.textContent='No device-local English voice is available. Read the reply on screen.';return;}
   const u=new window.SpeechSynthesisUtterance(reply.textContent);utterance=u;u.voice=voice;u.lang=voice.lang;u.onend=()=>finishPlayback(u,'Playback finished.');u.onerror=()=>finishPlayback(u,'Playback unavailable. Read the reply on screen.');update();status.textContent='Reading the AI reply using a device-local voice.';synthesis.speak(u);
  }catch{halt('Playback unavailable. Read the reply on screen.');}
 });
 stop.addEventListener('click',()=>halt('Voice stopped.'));
 controls.addEventListener('toggle',()=>{if(!controls.open)halt('Voice stopped.');});
 document.addEventListener('visibilitychange',()=>{if(document.hidden){consent.checked=false;halt('Voice stopped. Enable dictation again when ready.');}});
 if(textarea.form)textarea.form.addEventListener('submit',()=>halt());
 window.addEventListener('pagehide',()=>{consent.checked=false;halt();});
})();
