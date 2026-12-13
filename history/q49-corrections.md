# Q49: the corrections of the user per session (the revisit of H1, ADR-0045)

Counted 2026-12-13 by the assistant, by hand, from the logs of the sessions in `~/.claude/projects/` of this project
(the user agreed to the sample of 20 messages per session). The user can dispute any line below; a changed line changes
the table. The session `72949503` is the one that was running while this was counted: its 157 messages are those of
the moment of the count.

## Rules

- **Messages taken:** the messages of the user that are text typed by the user. Not counted as messages: results of
  tools, system notifications, the summaries a continued session starts with, the commands of the harness.
  986 messages in 23 sessions (Q49 said about 1050 before the system messages were removed).
- **Sample:** a session of 20 messages or fewer is counted whole; a longer one by 20 messages at the positions
  `floor(i * n / 20)` for `i = 0..19` (`n`: the messages of the session, counted from 0), so the first message is always
  in it and the rest are spread evenly: no choice by the reader.
- **A correction** is a message that rejects or amends what the assistant did or proposed: "no, I meant", a
  counter-proposal against the assistant's, a complaint about what it said or did, "stop", a reminder of what it forgot,
  an interruption. **Not a correction:** an answer to a question of choice ("yes", "no", "do b"), a new task, a question
  asked to understand ("explain", "I did not understand"), a report of a defect found in the program, a command.
- **Limit:** each message was read without the assistant's turn before it, only with the sequence of the sample, so the
  edge cases (a question that is also a challenge) were counted as a correction only where the text itself disputes
  something. A reader with the full turns would move some lines either way; the list is below for that.

## Result

| Session | First message | Messages | Sampled | Corrections | Share |
|---|---|---|---|---|---|
| f57ca4ae | 2026-11-14 | 28 | 20 | 5 | 25 % |
| 0f47f961 | 2026-11-14 | 22 | 20 | 4 | 20 % |
| 6b1e5cfc | 2026-11-15 | 35 | 20 | 2 | 10 % |
| e6f0626d | 2026-11-16 | 2 | 2 | 0 | 0 % |
| d053e612 | 2026-11-21 | 14 | 14 | 3 | 21 % |
| 63185cc9 | 2026-11-21 | 27 | 20 | 1 | 5 % |
| fc426889 | 2026-11-21 | 13 | 13 | 3 | 23 % |
| cda767e9 | 2026-11-21 | 63 | 20 | 4 | 20 % |
| 04235983 | 2026-11-22 | 37 | 20 | 5 | 25 % |
| e126aa58 | 2026-11-23 | 160 | 20 | 5 | 25 % |
| fd5b5c1e | 2026-11-26 | 40 | 20 | 10 | 50 % |
| 9d459d2b | 2026-11-27 | 80 | 20 | 4 | 20 % |
| da60631e | 2026-11-27 | 1 | 1 | 0 | 0 % |
| ea9e93a7 | 2026-11-28 | 92 | 20 | 7 | 35 % |
| 1a7ca432 | 2026-12-01 | 8 | 8 | 0 | 0 % |
| f2c6d0ba | 2026-12-04 | 109 | 20 | 6 | 30 % |
| d04e9085 | 2026-12-06 | 8 | 8 | 1 | 12 % |
| cdc983e5 | 2026-12-07 | 9 | 9 | 0 | 0 % |
| 83bcaf1f | 2026-12-08 | 60 | 20 | 5 | 25 % |
| 3b69acfa | 2026-12-09 | 10 | 10 | 3 | 30 % |
| 72949503 | 2026-12-12 | 157 | 20 | 7 | 35 % |
| 167b5fbc | 2026-12-12 | 1 | 1 | 0 | 0 % |
| 9e94227a | 2026-12-12 | 10 | 10 | 0 | 0 % |
| all | | 986 | 336 | 75 | 22 % |

Before 2026-11-27 (the date of ADR-0045): 42 of 189 (22 %). From 2026-11-27: 33 of 147 (22 %). One session of the second group
(`9e94227a`, 10 messages) is not about this project at all; without it the second group is 33 of 137 (24 %).

## What it says about H1

The share of corrections did not fall after ADR-0045: 22 % before, 22 % after (24 % without the off-topic session).
By this count the changes of the navigation of the agent (H1) did not lower the share of the user's corrections per
message; the count cannot say whether they would have been higher without them. A session with a different kind of
work changes the share more than the date does (the session of 2026-11-26, `fd5b5c1e`, is at 50 %: the design of the
questions and the specification itself; the sessions of one-word answers are at 0).

## The messages counted

Translated into English by the assistant on 2026-12-13, so that the project holds no Russian; the originals stay in the logs of the sessions. A line that ends in the middle of a word ends where the count cut it (150 characters). Two coarse expressions are rendered milder, marked with an asterisk (`abuse*`, `junk*`).

- f57ca4ae #4: everything except talking to me, keep in English, with me mostly in English too, only the output in Russian, repeat the last messa
- f57ca4ae #11: so maybe do not build a bypass bridge, just make sure that the latest ostree matches the latest btrbk snap?
- f57ca4ae #12: but etc can differ from version to version, I think a modern one is unlikely to fit the earliest version of the system?
- f57ca4ae #15: one thing is not accounted for here yet: whether backing up subvolumes makes sense, which we had justified by simple creation and deployment of an archive
- f57ca4ae #25: I ran the remaining commands, there is no need to give the absolute path for the project folder, I started the terminal in the project folder
- 0f47f961 #6: I do not get it, if we take the whole home, why install flatpak from the list? steam and its apps can be moved to a subvolume, th
- 0f47f961 #8: in principle I see it as unlikely that a user, within the snapshot rotation period, manages to exceed the space reserved for them d
- 0f47f961 #13: I do not know if there is sense in looking for files by a hard threshold, better to derive an average allowed rate of accumulation of changes, based on the allot
- 0f47f961 #18: but on the other hand installers decide themselves where to put their data and perhaps we should rather adapt to them, since the exceptions
- 6b1e5cfc #15: and why would I read e16 if you could just send me the commands that need superuser?
- 6b1e5cfc #24: your thinking is narrow. I meant that I am not happy that deleted data can hang in the history at all, because for me backups are al
- d053e612 #3: taking the system from an iso is a strange idea, if our program works inside the OS. Not a ~/NoBackup folder but a subvolume, the commented-out [retention] and [
- d053e612 #4: 1. I did not understand anything, we did not copy or change the immutable data of the system, why do we need an image if it will not be a source? 2. Quite poss
- d053e612 #6: "distrobox with root: its storage lives in /var/lib/containers inside the var subvolume and goes to the backup as ordinary files" check, I think there was a mom
- 63185cc9 #4: and with other tools you cannot analyse the boot and the work of the system, there is a pile of logs, right? this task could seemingly even be done headless
- fc426889 #1: No, I meant the health of the architecture, such a check was done at least once, but the criteria were not written down, but I think they should be written up for repea
- fc426889 #2: I do not recall 10 of the 11 items at all, so I will say it myself: check the architecture of the project, based on its main goal, check the division of tas
- fc426889 #12: replace with output of the number of commits and the period
- cda767e9 #9: Find the outdated wording of the rule in all documents of the project. That means even digging in the archive that is marked as archive-not-for-us
- cda767e9 #28: Step B7 (var): nothing will be taken. Offered: It sounds as if with y nothing from var will be backed up
- cda767e9 #31: in general "Nothing is taken unless selected" is not great in meaning. We could show the user a table with a choice of default settings that do
- cda767e9 #34: so rpm-ostree does exactly that, it is not our area of responsibility, if there are layerings we can hand them to rpm-ostree right in the course of the proce
- 04235983 #1: Your smartsnap-backup partition is running out of disk space; 38 MiB of space remaining (0%). There was a plan to recreate the backup volume to expan
- 04235983 #3: dude, can you not look yourself where the free space on the disk is?
- 04235983 #9: why abuse* the disk and install onto a clean one every time, if you can record the checksum of the new system and roll back with ostree and then comp
- 04235983 #14: somehow it is still long
- 04235983 #25: Documentation is not needed yet, the architecture has not hardened yet, for now it is extra debt, or are there counterarguments?
- e126aa58 #32: remove capture from the overview, look for other wordings that could refer in the name not only to the task but to the variables that enter it, sv
- e126aa58 #56: "updated the already installed runtimes to fresh versions from Flathub:" so during the run the loading of all sorts of junk* from the network is also switched on, ko
- e126aa58 #88: I meant is there some plus for the discipline of the project and architecture from being atomic-oriented
- e126aa58 #96: what does "do not want to move to an image" mean, we are not proposing to change the immutable part of the system, are we?
- e126aa58 #112: Goal: a wrapper over btrbk for Bazzite (primary) and other Fedora atomic desktops (secondary)
- fd5b5c1e #2: But theoretically on a system restore the directories restored from the backup subvolumes are byte-for-byte identical, so one can trace
- fd5b5c1e #4: well, functionally we already pretend there are users of alternative OSes
- fd5b5c1e #6: And why a neutral one? What is wrong with the prefix pointing to its system?
- fd5b5c1e #12: The network is needed after all. A fresh install from the ISO will install another version of the image, and step A3 will do a rebase to the recorded tag stable-45.20261117.1 A
- fd5b5c1e #14: I do not want "so that offline does not break unnoticed", I want nothing to break from going on the network
- fd5b5c1e #18: so the completeness of the match of the system with the previous one, without accounts, is determined by the user, although this is data that cannot be regenera
- fd5b5c1e #20: The differences consist of two parts: 1. Exclusions from the backup, the section [[exclude]], these are the user's decisions. 2. What must become new
- fd5b5c1e #24: [Request interrupted by user]
- fd5b5c1e #28: and why does the spec carry the origin of today's fact? our spec is an agent-friendly current plan by which the work goes, isn't it?
- fd5b5c1e #36: remove step 4 from 10.6 and the line about Read from ADR-0044. How can you change immutable adrs? Can they be made programmatically immutable, so tha
- 9d459d2b #12: check that this is exactly the next step, that there are no adrs that must be considered
- 9d459d2b #36: config-diff does not know that fstab describes the partitions of this install and as a result only the exclusions are collected in advance, and they are checked aga
- 9d459d2b #56: lib/flatpak, not lib. so why show this level?
- 9d459d2b #76: I did not understand what you base the need for two axes on
- ea9e93a7 #4: ADR-0076: TOML is convenient for a human: I do not care whether it is convenient for a human, did you ever ask whether I read such "technical" files? No, in 99
- ea9e93a7 #9: there is an agent hook for finding this out that you use, isn't there? "at the start of the session it no longer shows what is open."
- ea9e93a7 #50: 2. correction: there were random labels in the backup. The top two are for loss: C1 wipes the labels that a fresh system sets by itself, well on the system on
- ea9e93a7 #55: and what is bad about the second source with a small var? restore a less realistic system, realistic relative to what?
- ea9e93a7 #64: I am bothered by the wording "Found a Fedora Kinoite image in the VM". Found. And before that you did not see it? So it turns out you do not see the real actu
- ea9e93a7 #69: did you just explain m16 with facts? Let us have the full chain of m and open questions in sequence from the current one to the very last step
- ea9e93a7 #78: on the same terms, with a commit after each step and a search for examples before code. You can stop asking like this, it is part of afk by default
- f2c6d0ba #27: an explicit queue of next steps, but who will do it and by what principle? when there is no explicit queue there is nothing to go stale, although every contin
- f2c6d0ba #32: From practice this is close to a bottleneck in the theory of constraints and to the "gates" between stages; I name it from memory, I did not search for it separately. Well th
- f2c6d0ba #59: once more, what is this problem in essence
- f2c6d0ba #65: I thought it was already done like that. And did I confirm what rests on discipline?
- f2c6d0ba #87: and can the waiting limit be calculated from the size of the update or can we do without it altogether, assuming the system will give some flag in any case
- f2c6d0ba #92: not sure the list of facts will work and what it insures against
- d04e9085 #6: The program erases and overwrites the system - well, that is not true, the program only uses ready-made tools with confirmations at all sta
- 83bcaf1f #3: I meant why do check and status have the same output?
- 83bcaf1f #24: By the way why is there such a difference and a packed program at all, if the backup copies the one lying in build/, otherwise only if he conscio
- 83bcaf1f #33: The commands in it are typed by hand, not assembled from the description of the program's commands. why? Is there at least 1 worthy reason
- 83bcaf1f #39: when someone else uses this machine - for a fresh system for the backup extremely unlikely, I cannot imagine the use case
- 83bcaf1f #45: actually, stop
- 3b69acfa #1: what does the item "Make the copy?" A0 mean - why does it seem no default option is given? there is no total size of the difference after Do this y something spills out
- 3b69acfa #2: For a human this is not obvious. The text must say what Enter means, yes or no, and name the consequence, for example "Make the copy of the cur
- 3b69acfa #8: why are the edits not questions?
- 72949503 #7: only for the copy - why?
- 72949503 #15: this is said once, and the restore goes on. So what is the mechanism of finishing the restore? Is it consent in the terminal or detec
- 72949503 #54: This is the same class as the findings of the enumeration: a refusal or a format mismatch must stop, not be guessed I meant whether it is set through s
- 72949503 #94: no, we were still missing dictionaries for complete happiness. What can be clarified in the current documentation - clarify, what we fix in the process of the progr
- 72949503 #117: why did you decide to build an extra layer first, did you have architectural blindness?
- 72949503 #125: fine, but that is a separate step, not now
- 72949503 #141: to merge the questions into one plan and one question "Apply?" - I think this is reasonable, since answering yes yes yes is the only variant of successful completion
