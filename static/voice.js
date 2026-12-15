'use strict';
(()=>{
 const textarea=document.querySelector('textarea[name="message"]'), controls=document.getElementById('voice-controls');
 if(!controls||!textarea)return;
 const status=document.getElementById('voice-status'), dict=document.getElementById('voice-dictate'), stop=document.getElementById('voice-stop'), speak=document.getElementById('voice-speak'), consent=document.getElementById('voice-consent');
 const Recognition=window.SpeechRecognition||window.webkitSpeechRecognition;let recognition=null;
 function halt(){if(recognition){recognition.abort();recognition=null;}if(window.speechSynthesis)window.speechSynthesis.cancel();}
 function reset(){recognition=null;dict.disabled=!Recognition||!consent.checked;}
 if(!Recognition)status.textContent='Dictation is not supported by this browser. Typing still works.';
 dict.disabled=!Recognition||!consent.checked;
 consent.addEventListener('change',()=>{if(!consent.checked)halt();reset();});
 dict.addEventListener('click',()=>{if(!Recognition||!consent.checked||recognition)return;try{const r=new Recognition();recognition=r;r.lang='en-US';r.interimResults=false;r.continuous=false;dict.disabled=true;status.textContent='Listening for synthetic demo text…';r.onresult=e=>{if(recognition!==r||!consent.checked)return;const words=Array.from(e.results).map(x=>x[0].transcript).join(' ');textarea.value=(textarea.value+' '+words).trim().slice(0,1200);status.textContent='Review and edit the transcript before choosing Send.';};r.onerror=()=>{if(recognition===r)status.textContent='Dictation unavailable. Please type instead.';};r.onend=()=>{if(recognition===r)reset();};r.start();}catch{reset();status.textContent='Microphone unavailable. Please type instead.';}});
 stop.addEventListener('click',()=>{halt();reset();status.textContent='Voice stopped.';});
 const reply=Array.from(document.querySelectorAll('.companion-reply p')).pop();speak.disabled=!reply||!window.speechSynthesis;
 speak.addEventListener('click',()=>{if(!reply||!window.speechSynthesis)return;const voice=window.speechSynthesis.getVoices().find(v=>v.localService&&v.lang.toLowerCase().startsWith('en'));if(!voice){status.textContent='No local English voice is available. Read the reply on screen.';return;}window.speechSynthesis.cancel();const u=new SpeechSynthesisUtterance(reply.textContent);u.voice=voice;u.lang=voice.lang;window.speechSynthesis.speak(u);status.textContent='Reading the AI reply using a device-local voice.';});
 window.addEventListener('pagehide',halt);
})();
