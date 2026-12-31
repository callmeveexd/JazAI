# Calendar

JazAI can tell you what is on your Google, Outlook or Apple calendar. It needs no sign-in and no account permission: you give it a calendar's **private link** (or an exported file), and it reads that calendar on your computer. It can read events only. It can never add, change or delete one.

## Add a calendar (Settings > Internet Access > Calendar)

**Add online calendar link...** and paste the link. It is hidden while you type, kept only on this computer, never written to JazAI's logs, and shown by name only. Online calendars refresh every 30 minutes and when you press **Sync now**. If you are offline, JazAI keeps answering from the last copy.

**A calendar link works like a password: anyone who has it can see that calendar.** Do not share it. If it leaks, make a new link in your calendar app (the old one stops working) and add the new one.

Where to find the link (menu names change now and then):

- **Google Calendar**: calendar.google.com > Settings (gear) > pick the calendar on the left > **Integrate calendar** > **Secret address in iCal format**. (Some work or school accounts have this turned off by the administrator.)
- **Outlook.com / Microsoft 365**: Outlook on the web > Settings > Internet Access > Calendar > **Shared calendars** > **Publish a calendar** > choose the calendar and "Can view all details" > **Publish** > copy the **ICS** link. (Work or school accounts often cannot publish; then use a file export instead.)
- **Apple / iCloud**: in the Calendar app, right-click the calendar > **Share Calendar...** > turn on **Public Calendar** > **Copy Link** (it starts with webcal://). Anyone with the link can see it.

**Add calendar file...** is the offline alternative: export your calendar as an `.ics` file and pick it. It is read again whenever the file changes, but it does not refresh by itself. You can add several calendars of either kind; JazAI merges them.

## Ask

- what's on my calendar today / tomorrow / tonight
- what do I have this week / next week / this weekend
- do I have anything on Friday
- what's my next meeting (or event, or appointment)
- what's on my calendar (the next 7 days)

You can start with the assistant's name, for example "JazAI, what's on my calendar tomorrow?".

## How it stays safe

- Only `https://` links on the public internet are opened (a `webcal://` link is turned into `https://`). Addresses on your own computer or network are refused, including after redirects, and a redirect to an unencrypted address stops the sync.
- Nothing is sent except the request for the file. No cookies, no account, no other data.
- Downloads over 5 MB are refused, and only something that really is a calendar is saved.
- Questions are understood by plain rules, not the AI model. Event titles are only shown or spoken, never treated as commands.
- **Remove a calendar...** forgets the link and deletes JazAI's copy. The calendar itself is not touched.

## Good to know

- Repeating events (daily, weekly, monthly, yearly, with COUNT, UNTIL, exceptions and moved instances) are supported. Unusual repeat rules show only their first date.
- Times in other time zones are converted to your computer's time. If a calendar names a time zone Windows has no data for, its times are read as your local time.
- Long lists show the first 12 events and say how many more there are.
