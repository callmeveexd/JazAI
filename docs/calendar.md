# Calendar

JazAI can tell you what is on your calendar. There is no account and no sign-in: you give it one calendar file, and it reads that file on your computer every time you ask.

## Set it up

1. In your calendar app, export your calendar as an **.ics** file (Google Calendar: Settings > Import & export > Export; Outlook: File > Save Calendar; Apple Calendar: File > Export; Thunderbird: right-click the calendar > Export).
2. In JazAI open **Settings > Calendar > Choose calendar file...** and pick it. JazAI tells you how many events it found.
3. Export again whenever you want newer events. JazAI notices that the file changed.

**Stop using the calendar** forgets the file's location (the file itself is not touched).

## Ask

- what's on my calendar today / tomorrow / tonight
- what do I have this week / next week / this weekend
- do I have anything on Friday
- what's my next meeting (or event, or appointment)
- what's on my calendar (the next 7 days)

You can start with the assistant's name, for example "JazAI, what's on my calendar tomorrow?".

## Good to know

- Questions are understood by plain rules, not the AI model. Event titles are only shown or spoken, never treated as commands.
- Repeating events (daily, weekly, monthly, yearly, with COUNT, UNTIL, exceptions and moved instances) are supported. Unusual repeat rules show only their first date.
- Times in other time zones are converted to your computer's time. If a file names a time zone Windows has no data for, its times are read as your local time.
- Files over 5 MB are refused. Long lists show the first 12 events and say how many more there are.
- JazAI only reads the calendar. It cannot add, change or delete events.
