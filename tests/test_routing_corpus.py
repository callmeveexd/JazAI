"""A corpus of realistic messages run through the real routing, without carrying anything out.

Each line says where a message should go. "chat" lines matter most: a fixed rule must never take them.
"""
import unittest
from datetime import datetime
from unittest import mock

from app.core import (agenda, commands, guide_lookup, help_tools, home, home_actions, obsidian_write, reminders,
                      skill_app, skill_daily, skill_math, skills, subtasks, task_list, teardown, understand,
                      web_lookup, zim_library)
from app.ui.chat_app import JazAIWindow

NOW = datetime(2027, 1, 1, 10, 0)
ENTITIES = {"light.kitchen": "Kitchen Light", "lock.front_door": "Front Door", "climate.hall": "Thermostat",
            "switch.fan": "Fan", "sensor.outside": "Outside Temperature"}


class _Window:
    class engine:
        persona_settings = {"name": "JazAI"}

    fixed_rule = JazAIWindow.fixed_rule
    known_action = JazAIWindow.known_action


def route(message):
    """Where try_command would send the message. Only the parsers run, in its order."""
    name = "JazAI"
    if task_list.parse(message, _Window().known_action) is not None:
        return "tasks"
    asked = understand.request(message, lambda text: JazAIWindow.fixed_rule(_Window(), text), name)
    if help_tools.asked(asked, name):
        return "help"
    if subtasks.parse(asked, name) is not None:
        return "subtasks"
    if obsidian_write.parse(asked, name) is not None:
        return "note"
    reminder = reminders.parse(asked, NOW, name)
    if reminder is None or reminder.kind != "add":
        cleaned = skill_daily._clean(asked, name)
        if any(p.fullmatch(cleaned) for p in
               (skill_daily._CLEAR, skill_daily._SHOW, skill_daily._REMOVE) + skill_daily._ADD):
            return "list"
    if reminder is not None:
        return "reminder"
    if agenda.parse(asked, NOW, name) is not None:
        return "calendar"
    if home_actions.parse(asked, ENTITIES, set(ENTITIES), name) is not None or home.parse(asked, ENTITIES, name) is not None:
        return "home"
    if teardown.parse(asked) is not None:
        return "teardown"
    if guide_lookup.parse(asked, name) is not None:
        return "guide"
    if web_lookup.parse(asked, name) is not None:
        return "web"
    if skill_app.answer(asked, name) is not None:
        return "app"
    if skill_math.answer(asked, name) is not None:
        return "math"
    if skill_daily.answer(asked, name) is not None:
        return "daily"
    action = commands.parse(asked, commands.load_targets(), name)
    return "chat" if action is None else action.kind


CORPUS = {
    "chat": """
hi
hello there
hey jazai how are you
good morning
thanks so much
that was really helpful
lol ok
nevermind
i had a long day at work
can you tell me a joke
what do you think about cats
why is the sky blue
how do i make pancakes taste better
write me a poem about the sea
help me write an email to my boss asking for friday off
what should i cook tonight
i need help with my homework
i need some advice about my friend
i want to talk about something
i'm looking for a new hobby
give me ideas for a birthday party
show me an example of a for loop
go to bed
start over
play along with me
pause for a second and think about this
stop being so formal
next time be shorter
skip the intro and just answer
resume writing the story
open your mind a little
open to suggestions
launch was delayed again
run me through how vaccines work
what time should i go to bed
what time does the store close
what is the date of the moon landing
what day did the war end
how much time do i need to boil an egg
time flies when you're having fun
i set a timer but forgot about it
how does a timer circuit work
write a countdown timer in python
my alarm did not go off this morning
set the scene for a horror story
set up a study plan for me
make me a list of good books
can you list some healthy snacks
what should be on a camping packing list
i keep a grocery list in my head
add more detail to that
add some humor to the story
put that in simpler words
remove the last paragraph
delete what i said
cross that bridge when we get to it
take the dog for a walk was on my mind
remind me how to tie a tie
remind me what we talked about
i keep forgetting reminders are a thing
what is a reminder letter
note that i prefer short answers
take note of this the cake was great
write a note to my landlord about the heat
save that thought
what's a good way to stay on schedule
do you have any advice for meetings
how do i run a good meeting
i have a meeting tomorrow and i'm nervous
am i wrong for skipping the event
find a way to make this sound nicer
find my motivation
find the bug in this code
get me pumped up
give me a pep talk
show me how to be more confident
i need a guide through this hard time
give me a short guide to being a good friend
make a study guide for my history test
write a guide for new employees
find a guide dog trainer near me
how do i fix my sleep schedule
how can i start a conversation with a stranger
how do i make friends as an adult
how to find happiness
how do i get over a breakup
how can i cook for someone i love
search your feelings
look up to your elders is what my dad said
google is down again
read this and tell me what you think
read between the lines
what does this say about me
save the date for our wedding
learn from my mistakes
download speeds are slow today
download the rest of the story
get wiki pages to load faster how
i love reading wikipedia at night
version 2 of my essay is better
what version of python should i use
what is the latest version of windows
what's new with you
what's new in the world of science
are you sure about that
what can you do about my bad mood
can you help me
what can you tell me about rome
who are you voting for
turn the other cheek
turn this into a haiku
light the candles and write about it
is the door open to negotiation
lock in and help me focus
how warm is the sun
the fan of that band is me
what's the difference between cats and dogs
what is the meaning of life
what is love
what is a black hole
how much is a house in texas
half of me wants to quit
double check my grammar
square one is where i am
i have 2 dogs and 3 cats
i have 5 apples and i am happy
add salt to taste when cooking soup
divide and conquer is a strategy
first i woke up then i had coffee
i went to the store and bought milk
explain recursion and then give an example
thanks, then bye
ok cool
yes
no
continue
what do you mean
say that again
can you explain more
tell me about your day
roll with it
flip the script and argue the other side
pick a side in this debate
choose a name for my cat
how many days should i study before a test
how long until i get good at guitar
how many ounces of water should i drink a day
split the story into two chapters
tip me off if i'm wrong
convert this paragraph to bullet points
what percent of people are left handed
""",
    # near misses: words a rule knows, in ordinary talk
    "chat ": """
open up about your feelings
open your heart
launch into the story
open a savings account how
google it
google says otherwise
google maps keeps crashing on me
google has a lot of money
google drive vs dropbox
check my grammar for this meeting tomorrow
is this a good schedule for my day
show me a sample agenda for my team meeting
add a note of sarcasm
how do i make money fast
how do i build confidence
how do i find a therapist
how do i fix my code
search for meaning in life
find a way to relax
find my phone
grab me a coffee
fetch my files
cancel my subscription
delete my account
play chess with me
turn up the heat in this argument
what's on my mind
do i have any reason to worry
give me a schedule for today
give me a workout schedule for the weekend
read me a story
read my email
roll call
how long to boil an egg
lock the door on the way out is what mom said
""",
    "time": """
what time is it
whats the time
wat time is it
what time is it rn
what's the time now
hey jazai what time is it
what time is it please
can you tell me the time
tell me the time
do you have the time
current time
what time is it right now
what is the current time
whats the time right now
""",
    "date": """
what is the date
whats todays date
what day is it
what's the date today
what day is it today
today's date
what is today's date
what's the date please
can you tell me the date
what day of the week is it
what is todays date
""",
    "timer": """
set a timer for 5 minutes
set timer for 10 min
timer 5 minutes
5 minute timer
set a 2 minute timer
start a timer for 30 seconds
set an alarm for 10 minutes
can you set a timer for 1 hour
pls set a timer for 3 mins
set a timer for five minutes
start a 20 minute countdown timer
set a timer for an hour and a half
""",
    "reminder": """
remind me to call mom at 5 pm
remind me in 20 minutes to stretch
remind me to take the trash out tomorrow at 8am
can you remind me to feed the cat in 2 hours
set a reminder for 3pm to leave
remind me tmrw at 9 to email sam
list my reminders
show my reminders
what are my reminders
cancel reminder 1
delete all reminders
pls remind me in 10 min to check the oven
remind me on friday at 4 pm to water plants
""",
    "list": """
add milk to my shopping list
add eggs and bread to the grocery list
put apples on my shopping list
what's on my shopping list
whats on my to do list
show my to-do list
show me my shopping list
remove milk from my shopping list
clear my shopping list
clear my todo list
add call the bank to my to do list
cross off eggs from my grocery list
delete bread from my shopping list
can you add coffee to my shopping list
read my shopping list
""",
    "note": """
make a note: buy solder
take a note that the meeting moved
save a note saying the code is in the drawer
note down call the dentist
add a note: water the plants
save that to my notes
""",
    "math": """
what is 12 times 7
whats 5+5
(3 + 4) * 2
what is 23% of 80
what percent of 80 is 20
20% off 50
square root of 144
2 to the power of 10
what is a 20% tip on $48
split $120 4 ways
convert 5 miles to km
how many ounces in a pound
what is 70 f in celsius
2 cups in ml
60 mph in km/h
how many mb in 2 gb
give me 20 digits of pi
whats 15 x 3
what is 100 divided by 7
what's 45 plus 55
calculate 9 * 9
what is twelve times twelve
average of 4, 8 and 15
how much is 250 - 75
10 km to miles
what is 5 squared
start with 10 then double it
if i have 3 apples and buy 4 more how many do i have
pls what is 8 times 8
what is half of 90
solve 3*(2+5)
""",
    "daily": """
flip a coin
toss a coin
heads or tails
roll a die
roll 2d6
roll the dice
pick a random number between 1 and 100
how many days until christmas
how many days until march 3
what day of the week is july 4 2027
what's the date in 45 days
what is tomorrow's date
what day was yesterday
can you flip a coin
""",
    "app": """
what version are you
what verison are you
what version is jazai
what's new in this version
how do i change your voice
how do i update you
""",
    "help": """
help
.help tools
what can you do
what can u do
show me what you can do
list your commands
what features do you have
""",
    "volume": """
volume up
volume down
mute
unmute
turn it up
turn the volume down
make it louder
""",
    "media": """
pause
pause music
play music
next song
skip this song
previous track
stop the music
""",
    "app_open": """
open notepad
open calculator
""",
    "guide": """
find a zim for first aid
grab ifixit english zim
find a zim for cooking
use kiwix to grab survival wikis
download 1-3
download the first one
what have you learned
list my zim files
search my zim files for knots
pull up a guide how to tie a bowline
how do i solder a wire
how do i purify water
find a guide on first aid
find me a first aid guide
find a first aid zim pls
""",
    "web": """
look up the moon on wikipedia
search wikipedia for black holes
what does wikipedia say about rome
save wiki first aid
google python lists
search the web for the eiffel tower
serach wikipedia for tigers
can you look up saturn on wikipedia
read example.com
save that to my library
""",
    "subtasks": """
sub agent: write a small program that turns a button green
break this down: plan a weekend repair
""",
    "home": """
turn on the kitchen light
turn off the fan
is the front door locked
lock the front door
set the thermostat to 70
""",
    "tasks": """
square root of 144 then add 5 then double it
what time is it then flip a coin
add milk to my shopping list and set a timer for 5 minutes
set a timer for 5 minutes, flip a coin and mute
40 digits of pi then find a zim for first aid
first what is 2+2, then what day is it
tasks: what time is it, flip a coin, roll a die
what is 5 times 5; remind me to stretch in 10 minutes
open notepad and then volume up
what's on my shopping list then what time is it
what time is it and what is the date
flip a coin then write a poem about it
""",
}


def lines():
    for want, block in CORPUS.items():
        for message in block.strip().split("\n"):
            yield want.strip(), message


class RoutingCorpus(unittest.TestCase):
    def setUp(self):
        for patch in (mock.patch.object(home, "load", lambda: {"entities": ENTITIES}),
                      mock.patch.object(home_actions, "load_control", lambda: {"control": set(ENTITIES)}),
                      mock.patch.object(zim_library, "archives", lambda *a: ["first_aid.zim"])):
            patch.start()
            self.addCleanup(patch.stop)

    def test_every_message_goes_where_it_should(self):
        wrong = []
        for want, message in lines():
            got = route(message)
            expected = {"app_open": ("app",), "volume": ("volume",)}.get(want, (want,))
            if got not in expected:
                wrong.append("%s -> %s: %s" % (want, got, message))
        self.assertEqual(wrong, [], "\n" + "\n".join(wrong))


if __name__ == "__main__":
    unittest.main()
