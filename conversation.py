"""Reviewed, nonclinical conversational replies. No raw text or inferred emotional profiles stored."""
import re
import unicodedata
import planner

FOLLOWUPS = {
    'identity': r'(?:are you (?:a real person|human|an ai)|who am i talking to)[?.! ]*',
    'example': r'(?:(?:can|could|would) you (?:give|show) me an example|can i see an example|give me an example|show me an example|an example|what would that look like|for example)[?.! ]*',
    'compare': r'(?:can you compare (?:them|the options)|compare the options|what.s the difference|which approach makes sense)[?.! ]*',
    'first_action': r'(?:what.s the first action|what can i do in five minutes|give me a concrete first step|what exactly should i do first)[?.! ]*',
    'greeting': r'(?:hey(?: there)?|hi(?: there)?|hello|good morning|good afternoon|good evening)[!. ]*',
    'thanks': r'(?:thanks(?: so much)?|thank you(?: so much)?|that helps|great|awesome|perfect)[!. ]*',
    'explain': r'(?:why(?: this| that| that task| this task)?|why do you suggest (?:that|this)|why is that important|why should i do that first|what do you mean|can you explain(?: that)?)[?.! ]*',
    'smaller': r'(?:can you |could you )?(?:make (?:it|that|this) (?:easier|smaller|simpler)|something (?:easier|smaller|simpler)|too much|that.s too much|that feels like too much|where do i begin)[?.! ]*',
    'restart': r'(?:i (?:didn.t|couldn.t) (?:do it|finish(?: it)?|get it done)|i got nothing done|i missed (?:a day|my goal|my deadline)|i fell behind|i didn.t get around to it)[?.! ]*',
    'done': r'(?:i (?:did it|finished(?: it)?|completed it|got it done)|done|finished)[?.! ]*',
    'choice': r'(?:what are my options|is there another way|can we try another approach|can we do something different|that won.t work|not that|something else)[?.! ]*',
    'unclear': r'(?:i don.t know|not sure|i.m not sure|help me decide|i.m confused)[?.! ]*',
}

# Only explicit time requests, not arbitrary numbers in a message.
TIME_REQUEST = re.compile(
    r"(?:i (?:only )?have|i've got|i have got|just|only|i can spare|i can spend|i can set aside|i have about)\s+"
    r"(?P<minutes>\d{1,3})\s*(?:minutes?|mins?)(?:\s+(?:today|right now|left|to spare|for this))?"
    r"(?:[.!?,; ]+(?:what (?:can|should) i (?:do|work on)(?: first| next| today)?|what's realistic|how should i use (?:it|that time)|help me choose a next step))?[?.! ]*"
)


def normalize(text):
    return unicodedata.normalize('NFKC', text).casefold().replace('’', "'").strip()


def explicit_minutes(text):
    match=TIME_REQUEST.fullmatch(normalize(text))
    return int(match['minutes']) if match else None


def intent(text):
    t=normalize(text)
    for key,pattern in FOLLOWUPS.items():
        if re.fullmatch(pattern,t):return key
    if explicit_minutes(text) is not None:return 'time'
    return None

def reply(text,kind,goal,checkin,style):
    step=next((s for s in goal['steps'] if not s['done']),None) if goal else None
    budget=min(goal['minutes'],step['minutes']) if step else 0
    if checkin is not None:budget=min(budget,checkin['available'])
    if kind=='time':
        minutes=explicit_minutes(text)
        if minutes is None:return None
        budget=min(budget,minutes)
    name=step['title'] if step else None
    if kind=='identity':return "I'm an AI planning tool, not a person or healthcare provider. I can help you organize practical goals, explore options and work through next steps."
    if kind=='greeting':return (f"Hey! Your next milestone is {name}. Want to make a quick plan for today, look at your progress, or talk through what to do next?" if step else "Hey! Want to pick a practical goal or organize your week?")
    if kind=='thanks':return "You're welcome! We can leave it there, or look at a next step if that would be useful."
    if kind=='done':return (f"Nice work. If you finished {name}, mark that milestone complete in your goal workspace. Then I can use the updated progress to suggest what comes next." if step else "Nice work. Your goal workspace shows your recorded progress; you can review it or choose a new goal.")
    if not step:return "Which project would you like to work on? Choose a goal above, or create a new one in your workspace."
    if kind=='explain':return f"The reason I suggested {name} is that it's your first unfinished milestone. It gives you something concrete to work on before moving further through the plan. Does that fit your priorities, or would a different goal make more sense?"
    if budget==0:return "You've got no available work time in this plan today. It's fine to leave the task for another work block. Want to review your next scheduled milestone instead?"
    small=min(5,budget)
    if kind=='smaller':return f"Sure — let's make {name} more manageable. Spend {small} minute(s) opening the materials and identifying the smallest piece you can finish. Would a short checklist or a different approach help more?"
    if kind=='restart':return f"No need to redo the whole plan. {name} is still your next recorded milestone. Try {small} minute(s) to get started, then decide whether to continue. What got in the way: time, materials, or not knowing where to start?"
    if kind=='choice':return f"Absolutely. For {name}, we could either spend {budget} minute(s) on the work itself or use {small} minute(s) to prepare and schedule the rest. Which fits your day better?"
    if kind=='unclear':return f"We can narrow it down. For {name}, would it help more to see a small first action, compare two approaches, or review the deadline?"
    if kind=='time':
        if budget<=2:return f"That gives us {budget} minute(s) for {name}. Pick one small preparation step, such as opening the materials or writing the first task. Leave the rest for another block; your saved schedule stays the same."
        return f"That gives us {budget} minute(s) for {name}. Use the first 2 to get your materials ready and the remaining {budget-2} on one small piece. If you don't finish, leave yourself a note for the next block. This doesn't change your saved schedule."
    return None

# Encrypted, short-lived browser-held exchanges, not a database transcript.
import base64, json, secrets, time
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.exceptions import InvalidTag
_THREAD_KEY=secrets.token_bytes(32)
THREAD_TTL=600
THREAD_LIMIT=3
TOKEN_LIMIT=60000

def valid_history(history):
    return isinstance(history,list) and 1<=len(history)<=THREAD_LIMIT and all(
        isinstance(item,dict) and set(item)=={'question','answer'} and
        all(isinstance(v,str) and 0<len(v)<=1200 for v in item.values()) for item in history)

def issue_thread(session,nonce,goal_id,appointment,revision,message,answer,now=None,history=None):
    previous=history if valid_history(history) else []
    exchanges=(previous+[{'question':message,'answer':answer}])[-THREAD_LIMIT:]
    if not valid_history(exchanges):raise ValueError('Invalid conversation context.')
    payload={'expires':int(time.time() if now is None else now)+THREAD_TTL,'nonce':nonce,'goal':goal_id,'appointment':appointment,'revision':revision,'exchanges':exchanges}
    iv=secrets.token_bytes(12)
    data=json.dumps(payload,ensure_ascii=False,separators=(',',':')).encode()
    token=base64.urlsafe_b64encode(iv+AESGCM(_THREAD_KEY).encrypt(iv,data,('coaching-thread-v16:'+session).encode())).decode()
    if len(token)>TOKEN_LIMIT:raise ValueError('Conversation context too large.')
    return token

def read_history(token,session,nonce,goal_id,appointment,revision,now=None):
    if not isinstance(token,str) or not token or len(token)>TOKEN_LIMIT:return None
    try:
        raw=base64.b64decode(token,altchars=b'-_',validate=True)
        if len(raw)<29:return None
        p=json.loads(AESGCM(_THREAD_KEY).decrypt(raw[:12],raw[12:],('coaching-thread-v16:'+session).encode()))
        if p['expires']<=int(time.time() if now is None else now) or p['nonce']!=nonce or p['goal']!=goal_id or p['appointment']!=appointment or p['revision']!=revision:return None
        return p['exchanges'] if valid_history(p['exchanges']) else None
    except (InvalidTag,ValueError,KeyError,TypeError,AttributeError):return None

def read_thread(token,session,nonce,goal_id,appointment,revision,now=None):
    history=read_history(token,session,nonce,goal_id,appointment,revision,now)
    return history[-1] if history else None
