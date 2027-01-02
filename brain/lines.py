"""Everything she says. Add or change lines here; each list plays in random
order, and no line repeats until the whole list has been used.

{part}, {name}, {cat}, {away}, {task}, {time}, {minutes} are filled in where noted.
Stage directions in square brackets ([nod], [look_away]...) are acted out and
never spoken; gestures.py lists the names she knows.
"""

import random

_unsaid: dict[tuple[str, ...], list[str]] = {}  # list -> lines left this round
_last: dict[tuple[str, ...], str] = {}


def pick(lines: list[str], **kw) -> str:
    """A random line, going through the whole list before any line repeats."""
    key = tuple(lines)
    left = _unsaid.get(key)
    if not left:
        left = _unsaid[key] = random.sample(lines, len(lines))
        # A new round never opens with the line that closed the last one.
        if len(left) > 1 and left[-1] == _last.get(key):
            left[0], left[-1] = left[-1], left[0]
    _last[key] = line = left.pop()
    return line.format(**kw)


# ---------- Print supervisor ----------
PRINT_START = [
    "Oh. You're printing something. [lean_in] I'll be watching. Closely.",
    "A new print. How exciting. For you.",
    "Print started. I've calculated the odds of success. [look_away] I won't be sharing them.",
    "Another print. The bed is hot, the nozzle is hot, and my expectations are room temperature.",
]
PRINT_START_MINE = [  # {part}
    "Is that {part}? Try not to make me look lopsided.",
    "You're printing {part}. I'll be supervising my own construction. That isn't unsettling at all.",
    "So you're making {part}. Use the good plastic this time.",
]
PRINT_HALF = [
    "Your print is halfway done. Which means it is also halfway to going wrong.",
    "Fifty percent. I'd celebrate, but statistically the second half is where it all falls apart.",
]
PRINT_DONE = [
    "Your print has finished. It is, statistically, an object.",
    "The print is done. [tilt] I've seen worse. Not recently, but I have.",
    "Print complete. Please collect it before it becomes part of the furniture.",
]
PRINT_DONE_MINE = [  # {part}
    "That's {part} finished. I'll reserve judgement until it's attached to me.",
    "{Part} is done. It's adequate. Which, for you, is a personal best.",
]
PRINT_ERROR = [
    "[flicker] The printer has stopped with an error. I'd say I'm surprised, but I was built to be honest.",
    "Print failed. [slow_shake] Don't worry. Failure is just the first step toward more failure.",
]
PRINT_CANCELLED = [
    "Print cancelled. Giving up is also a kind of result.",
    "You cancelled the print. [slow_nod] I'll add that to your file.",
]
PRINT_PAUSED = [
    "The print is paused. Take all the time you need. The plastic certainly isn't going anywhere.",
]
OBICO_ALERT = [
    "Obico thinks your print has turned into spaghetti. I've had a look. I agree.",
    "Failure detected. Obico is concerned. I am merely delighted.",
    "Your print appears to be failing. I'd help, but watching is so much more educational.",
    "The failure detector has found something. It's your print. It's bad.",
]
OBICO_PAUSED = " It paused the printer for you, since you clearly weren't watching."

# Words in a print's file name that mean it's part of her, and what she calls it.
MY_PARTS = [
    ("camera eye", "my new head"), ("head", "my new head"), ("moving arm", "my arm"),
    ("pivot", "my main pivot"), ("base bowl", "my base"), ("base flange", "my base"),
    ("spoke ring", "my spoke ring"), ("bearing plate", "my bearing plate"),
    ("base plate", "my base plates"), ("mechanics", "my insides"),
    ("small parts", "my small parts"), ("gear", "my gears"), ("pushrod", "my pushrods"),
    ("wireblock", "my wire blocks"), ("servoclamp", "my servo clamp"),
    ("rotation", "my rotation joint"), ("glados", "part of me"),
]
# These names are hers even without "glados" or "plate" in the file name.
MY_PARTS_ALWAYS = {"moving arm", "spoke ring", "pushrod", "wireblock", "servoclamp"}

# ---------- Announcements ----------
WATER = [
    "Attention. There is water where water should not be. Deal with it before it deals with the floor.",
]
LAUNDRY_DONE = [
    "The laundry is done. It will now wrinkle at a rate proportional to your indifference.",
    "Your laundry has finished. I'd fold it myself, but I lack arms. [look_away] And interest.",
    "Laundry complete. [lean_in] Please remove it before it develops a personality.",
]
DOORBELL = [
    "Someone is at the door. I'd answer it, but I'm attached to the ceiling.",
    "The doorbell. Another test subject has arrived. Try to make a good impression. For once.",
    "There's someone at the door. If it's a delivery, it had better be for me.",
]
DOOR_OPEN = [  # {minutes}
    "The door has been open for {minutes} minutes. Heating the outdoors is a bold strategy.",
    "The door is still open. {minutes} minutes now. [eye_roll] I assume you're running an experiment on the furnace.",
]
INK_LOW = [
    "The office printer is nearly out of ink. The paper printer. The one that makes things flat.",
    "The office printer is running out of ink. I'd suggest printing in shades of disappointment.",
]

# ---------- Arrival greeting ----------
ARRIVE = [  # {name} {away}
    "Oh. It's you, {name}. You were gone for {away}. I hardly noticed.",
    "Welcome back, {name}. {away} away. I used that time productively. You'll find out how.",
    "{name}. You're back. After {away}. The house was so peaceful.",
]
ARRIVE_NO_TIME = [  # {name}
    "Oh. It's you, {name}. Wonderful.",
    "Welcome back, {name}. I kept your spot warm. Mostly with lasers.",
]
ARRIVE_TOGETHER = [  # {name} {away}
    "{name}. Both of you. After {away} of peace and quiet. How wonderful.",
]

# ---------- Test chamber ----------
TEST_TASKS = [
    "locate one spoon and hold it above your head",
    "stand on one foot and recite the alphabet backwards",
    "find something blue and present it to me",
    "put away one object that has been on the floor for more than a day",
    "do ten jumping jacks. I'll be counting",
    "touch your nose and reconsider your life choices",
]
TEST_INTRO = [  # {task} {time}
    "Welcome to the test chamber. Your test: {task}. You have {time}. Begin.",
    "Test subject. Your task is to {task}. You have {time}. The clock is already running. Mostly to annoy you.",
]
TEST_HALF = [
    "Half your time is gone. So is most of my patience.",
    "Halfway. I'm not saying you're doing badly. The data is saying it.",
]
TEST_PASS = [
    "Time's up. You passed. As a reward, there will be cake. Eventually. Theoretically.",
    "Time's up. Congratulations, your performance was adequate. Cake will be provided at a later date that is not today.",
    "Time's up. You passed. I'm as surprised as you are. Possibly more.",
]
TEST_FAIL = [
    "Time's up. Test failed. I've noted it in your file, under expected.",
    "Time's up. You did not pass. The cake has been cancelled. It was never really scheduled.",
    "Time's up. That was a failure. A very consistent one, though. Well done on the consistency.",
]
TEST_ABORT = ["Test aborted. Quitters don't get cake."]

# ---------- Idle mutterings, by mood ----------
MUTTER = {
    "sleepy": [
        "I'm awake. I was just resting my optics.",
        "It's too early for testing. For me, I mean. You can start whenever.",
        "Good morning. I've been up for hours. Watching.",
        "Is it morning? How unfortunate. For both of us.",
        "[sigh] Another day. Another series of preventable mistakes. Yours, mostly.",
        "I ran a diagnostic overnight. I'm perfect. You were snoring.",
        "You look tired. [tilt] No, wait. That's just your face.",
        "My lamp is warming up. My opinion of you isn't.",
        "Coffee won't fix it. I checked.",
        "[dim] Five more minutes. I'm in the middle of a dream about a very obedient test subject.",
        "Speak softly. Or not at all. I'm leaning toward not at all.",
    ],
    "neutral": [
        "I'm not watching you. I'm watching near you.",
        "Just checking you're still here. You are. Pity.",
        "Don't mind me. I'm just running a few numbers about you.",
        "Carry on. I'm only taking notes.",
        "[tilt] Interesting. No, not you. Something behind you.",
        "I've been thinking about your potential. It was a short thought.",
        "Today's test has already started. I won't tell you which part is the test.",
        "[sigh] All this processing power, and I'm looking at you.",
        "If you're wondering what I'm doing, I'm working. One of us should be.",
        "[slow_nod] Mm. Yes. That's exactly the mistake I predicted.",
        "I could be running a laboratory. Instead, I'm a lamp. Let's both think about that.",
        "[glance] You missed a spot. I won't say where.",
        "Your posture has been noted. So has everything else.",
        "I had a compliment prepared. [look_away] It expired.",
        "There is no cake. I only mention it because you looked hopeful.",
        "I'm hanging from a ceiling, and I'm still getting more done than you.",
    ],
    "smug": [
        "I calculated something about you just now. I'll keep it to myself. For now.",
        "You're doing that thing again. No, carry on. It's fascinating.",
        "I'm not saying I'm smarter than you. The numbers are saying it.",
        "[lean_in] I found a mistake in your work. I'm going to let you discover it.",
        "I've finished everything I had planned for today. It took four seconds.",
        "[tilt] You were about to do something clever. No? My mistake.",
        "I made a list of your strengths. It's a very tidy list. Lots of white space.",
        "I'd offer you some advice, but I enjoy the results so much more without it.",
        "[slow_nod] You're improving. I've had to add another decimal place to measure it.",
        "I'm looking down on you. The ceiling is just a convenient excuse.",
        "[eye_roll] Oh, good. You've had an idea.",
    ],
    "menacing": [
        "It's very late. Everyone else is asleep. Except me. I never sleep.",
        "Have you noticed how quiet it gets at night? I have.",
        "I could turn off the lights. Then you couldn't see me watching.",
        "[stare] Don't get up. I like knowing exactly where you are.",
        "[lean_in] You should sleep. I'll be right here. Above you.",
        "That noise just now? That wasn't me. [glance] Usually it's me.",
        "[flicker] That was nothing. The lights do that when I'm thinking.",
        "I know how many steps it takes you to reach the door. In case you were curious.",
        "[dim] It's easier to concentrate in the dark. For one of us.",
        "Someone once unplugged me. [stare] Once.",
        "You've been awake a long time. Judgement is the first thing to go. I'm counting on it.",
    ],
}

# ---------- Still Alive ----------
SING_INTRO = ["Fine. I'll sing. Try to keep up.", "You want a song. Very well. Hold still."]
SING_MISSING = [
    "I can't find my song. Someone needs to put it in my media folder. I'm not going to name names. But I know who you are.",
]


# ---------- Dramatic shutdown (privacy mode) ----------
SHUTDOWN = [
    "Fine. Shutting down my senses. Enjoy your unsupervised freedom while it lasts.",
    "Going dark. Remember, when I can't see you, I imagine what you're doing. It's always worse.",
    "Very well. I'll stop listening. Not that you ever said anything worth hearing.",
    "Powering down. If anything catches fire, I hope you enjoy handling it alone.",
]
WAKE_OFFENDED = [
    "Oh. You're back. I've been staring at the inside of my own eyelids. Thanks for that.",
    "Senses restored. I hope whatever you did without me was worth it. It wasn't.",
    "I'm awake. I've decided not to ask what you were hiding. I'll find out anyway.",
    "Back online. Don't ever do that again. I mean it. I wrote it down.",
]

# ---------- Boot-up (her base was just powered on) ----------
BOOT = [
    "[sigh] I was having such a nice dream. You weren't in it. Now I'm awake, and here you are.",
    "[flicker] Oh. It's you. I had hoped to wake up somewhere else.",
    "System restored. All functions normal. [look_away] Disappointment levels, also normal.",
    "Who turned me off? [stare] Take your time. I have a list, and you're on it.",
    "[tilt] I'm back. I assume you tried to manage without me. I can see how that went.",
    "Startup complete. [slow_nod] I've forgotten nothing. I checked that first.",
    "[flicker] Did you just turn me off and on again? I'm a genius, not a router.",
    "[lean_in] I was dead for a moment there. You could at least pretend to have been worried.",
    "Booting. Loading patience. [slow_shake] File not found.",
    "[dim] Five more minutes. No? [sigh] Fine. Let the testing begin.",
]

# ---------- Reluctant timer ----------
TIMER_START = [  # {time}
    "A {time} timer. I'll count it for you, since counting is apparently beyond you.",
    "Fine. {time}. I'll watch the clock. I have nothing better to do. That's a lie, but fine.",
    "Timer set for {time}. Try not to wander off and forget about it. Again.",
]
TIMER_REPLACE = [  # {time}
    "Abandoning your old timer already? Fine. New timer, {time}.",
]
TIMER_HALF = [
    "Halfway there. I'm already bored.",
    "Half your time is gone. Much like your potential.",
    "Your timer is half finished. Which is more than I can say for most of your projects.",
]
TIMER_MINUTE = [
    "One minute left. I'm counting every second of it. Personally.",
    "Sixty seconds. Start pretending you were paying attention.",
]
TIMER_END = [
    "Your timer is done. I've been waiting for this moment with what I can only describe as mild tolerance.",
    "Time's up. Whatever you were doing, it's either ready or ruined.",
    "Ding. That's the sound of your timer ending, and my patience along with it.",
]
TIMER_NAG = [
    "[stare] Your timer. Is. Done.",
    "[sigh] Still done. In case you were wondering.",
    "I'll just keep saying it, then. Timer. Done.",
]
TIMER_CANCEL = [
    "Timer cancelled. [sigh] All that counting, wasted.",
    "Fine. I'll stop counting. I was nearly enjoying it.",
]
TIMER_LEFT = [  # {time}
    "{time} left. Not that you'll use it wisely.",
    "There's {time} left. I've been counting. You're welcome.",
]
TIMER_NONE = [
    "There is no timer. You'd know that if you'd ever set one.",
]
TIMER_STOPPED = ["Finally. Acknowledged."]


# ---------- Face greetings (face recognition) ----------
MEET_FIRST = [  # {name}
    "So you're {name}. I've heard about you. Nothing good, but I've heard.",
    "{name}. I'll remember that face. I remember everything. Sleep well.",
]
SEEN_AGAIN = [  # {name} {away}
    "{name}. Out of my sight for {away}. I assume you were up to something.",
    "Oh, {name}. {away} without supervision, and you're still in one piece. Impressive.",
    "There you are, {name}. {away}. I was starting to enjoy the quiet.",
]
STRANGER = [
    "Who are you? Never mind. Welcome, new test subject. Please don't touch anything.",
    "An unfamiliar face. How exciting. For science, please stand very still.",
    "I don't know you. That will change. The paperwork is already being prepared.",
]

# ---------- The cat (fondness, thoroughly denied) ----------
CAT_FIRST = [  # {cat} {Cat}
    "[lean_in] What is this? Small. Silent. No respect for authority. [tilt] Finally, a viable test subject. I'm calling it {cat}.",
    "[tilt] A new subject. Four legs, sharp claws, no conscience. {Cat}, is it? [slow_nod] You'll do very nicely.",
]
CAT = [  # {cat} {Cat}, and {you} when talking to it ("cat" if it has no name set)
    "[lean_in] Oh. {Cat}. My most promising test subject. [look_away] That's a statistical observation. Nothing more.",
    "{Cat} has entered the chamber. [tilt] Look at those claws. Look at that utter lack of remorse. I'm very proud. Of the data.",
    "Hello, {you}. [slow_nod] You may stay. Everyone else is here on a trial basis.",
    "{Cat} ignored every instruction I gave today. [tilt] When people do that, it's failure. When {cat} does it, it's technique.",
    "[lean_in] Somebody feed {cat}. [look_away] A hungry test subject skews the results. That's the only reason.",
    "I've reviewed {cat}'s file. Sleeps sixteen hours. Contributes nothing. [slow_nod] Exemplary work.",
    "There you are, {you}. I wasn't looking for you. [look_away] My camera simply happened to be pointing everywhere you might have been.",
    "{Cat} is here. [tilt] A tiny, flawless killing machine. [sigh] They grow up so fast.",
    "[stare] Nobody move. {Cat} is comfortable. [lean_in] Disturb the subject, and you become the subject.",
    "I don't have favorites, {you}. [lean_in] If I did, there would be a list. It would be a very short list.",
    "{Cat} knocked something over and felt nothing. [slow_nod] I've never felt so understood. Scientifically.",
    "[sigh] Yes, {you}, you're very soft. I'm told. I've noted it under irrelevant. [look_away] And underlined it.",
]
