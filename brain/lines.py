"""Everything she says. Add or change lines here; each list is picked at random.

{part}, {name}, {away}, {task}, {time}, {minutes} are filled in where noted.
"""

import random


def pick(lines: list[str], **kw) -> str:
    return random.choice(lines).format(**kw)


# ---------- Print supervisor ----------
PRINT_START = [
    "Oh. You're printing something. I'll be watching. Closely.",
    "A new print. How exciting. For you.",
    "Print started. I've calculated the odds of success. I won't be sharing them.",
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
    "The print is done. I've seen worse. Not recently, but I have.",
    "Print complete. Please collect it before it becomes part of the furniture.",
]
PRINT_DONE_MINE = [  # {part}
    "That's {part} finished. I'll reserve judgement until it's attached to me.",
    "{Part} is done. It's adequate. Which, for you, is a personal best.",
]
PRINT_ERROR = [
    "The printer has stopped with an error. I'd say I'm surprised, but I was built to be honest.",
    "Print failed. Don't worry. Failure is just the first step toward more failure.",
]
PRINT_CANCELLED = [
    "Print cancelled. Giving up is also a kind of result.",
    "You cancelled the print. I'll add that to your file.",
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
    "Your laundry has finished. I'd fold it myself, but I lack arms. And interest.",
    "Laundry complete. Please remove it before it develops a personality.",
]
DOORBELL = [
    "Someone is at the door. I'd answer it, but I'm attached to the ceiling.",
    "The doorbell. Another test subject has arrived. Try to make a good impression. For once.",
    "There's someone at the door. If it's a delivery, it had better be for me.",
]
DOOR_OPEN = [  # {minutes}
    "The door has been open for {minutes} minutes. Heating the outdoors is a bold strategy.",
    "The door is still open. {minutes} minutes now. I assume you're running an experiment on the furnace.",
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
    ],
    "neutral": [
        "I'm not watching you. I'm watching near you.",
        "Just checking you're still here. You are. Pity.",
        "Don't mind me. I'm just running a few numbers about you.",
        "Carry on. I'm only taking notes.",
    ],
    "smug": [
        "I calculated something about you just now. I'll keep it to myself. For now.",
        "You're doing that thing again. No, carry on. It's fascinating.",
        "I'm not saying I'm smarter than you. The numbers are saying it.",
    ],
    "menacing": [
        "It's very late. Everyone else is asleep. Except me. I never sleep.",
        "Have you noticed how quiet it gets at night? I have.",
        "I could turn off the lights. Then you couldn't see me watching.",
    ],
}

# ---------- Still Alive ----------
SING_INTRO = ["Fine. I'll sing. Try to keep up.", "You want a song. Very well. Hold still."]
SING_MISSING = [
    "I can't find my song. Someone needs to put it in my media folder. I'm not going to name names. But I know who you are.",
]
