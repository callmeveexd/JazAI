# Reminders

Type or say what you want to be reminded of and when. JazAI understands these with plain rules, not the AI model, so only what you type or say can create one. Nothing goes to the internet.

**Add**
- remind me to call mom in 20 minutes
- remind me in an hour to stretch
- remind me to take my pills at 8 pm
- remind me tomorrow at 9 to send the report
- remind me on Friday at 3 pm to pay rent
- remind me to call dad on 5 January
- remind me to go to the gym tonight / this evening / this afternoon

A time without am or pm means the next time that happens (so "at 5" at 2:30 pm is 5 pm today). A day with no time means 9:00 in the morning.

**List and cancel**
- what are my reminders
- cancel reminder 2
- cancel the reminder about milk
- clear all reminders

**When it is time:** JazAI shows the reminder in the chat, beeps, shows it as the orb's caption and says it aloud if voice is on. JazAI checks every 15 seconds. Reminders are saved in `%LOCALAPPDATA%\JazAI\config\reminders.json`, so they survive closing JazAI. One that came due while JazAI was closed is announced as "Missed reminder" a few seconds after the next start.

Limits: 100 waiting reminders, 200 characters each, up to a year ahead. Reminders work from the companion device too, since it uses the same chat.

Not included yet: repeating reminders ("every day") and reminders made from your calendar's events.
