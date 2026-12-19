# Background, memory and schedules (Beta)

Beta features are off by default (Settings → Beta). They work, but they're newer and may change.

## Background mode (Linux)

OpenSkydive works on its own invisible screen with its own browser, so you keep using yours. Turn on *Show the pill in
background mode* to see what it's doing. With *Wait until I'm away* on, a background task that starts while you're
using the computer waits until you've been idle for a bit.

## Memory

It keeps short facts about you between sessions ("prefers window seats", "works at Acme") in `~/.openskydive/memory.md`
and uses them when they help. Settings → Beta → Memory → *Edit* shows the list; delete anything you don't want it to
know.

## Check-ins and schedules

It can wait and check back ("tell me when the build finishes", "check the price again in an hour"), or run a task on
a schedule ("every weekday at 9, summarise my unread email"). Just ask. Schedules are kept in
`~/.openskydive/schedules.json` and run while the app is open.

## Windows and Camera

See [Windows](windows.md) and [Camera](camera.md).
