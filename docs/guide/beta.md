# Background, memory and schedules (Beta)

Beta features are off by default (Settings → Beta). They work, but they're newer and may change.

## Background mode (Linux)

OpenSkydive works on its own invisible screen with its own browser, so you keep using yours. Turn on *Show the pill in
background mode* to see what it's doing.

## Not while you're using the computer

With *Don't start while I'm using the computer* on (the default), a check-in or schedule that comes due while you're
using the mouse or keyboard waits until you've left them alone for 30 seconds. The pill says *Check-in: starts when
you're idle*. A check-in only waits if you've used the computer since it was set, so just watching doesn't hold it up,
and a drifting pointer (common on TrackPoints) isn't counted.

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
