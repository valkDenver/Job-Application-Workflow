---
description: Connect my tools to the online tracker (the portal) the person who onboarded me set up for me; also undo it
---

Connect this folder to my online tracker. Plain words, one step at a time, and wait for me where a step says so. Run every command from this folder (python3 instead of python on a Mac). Never ask me to paste the setup, a key or a password into this chat: the setup stays on my clipboard and the script reads it from there. Never print it, and never write it into a file.

If I said "disconnect" or "go back to Excel", go to GOING BACK at the end instead.

1. UPDATE. Only if this folder is inside a git clone (the folder above this one holds a hidden `.git` folder, or `git rev-parse --is-inside-work-tree` says true): run `git pull` and tell me in one line what happened. If it is not a git clone, skip this and say nothing about it.

2. THE PORTAL. Ask me for the portal address from the welcome message I got from the person who onboarded me, then ask me to open it in my browser and sign in with my email. If I have no welcome message, tell me to ask them for it, and stop.

3. COPY. Tell me to click **Connect my tools** in the portal. It copies the setup for me, and the portal then says "Copied. Go back to Claude and say done." Wait until I say done. Do not ask me to paste anything here.

4. CONNECT. Run `python Tools/setup_check.py --connect` (`python3` on a Mac).
   - `CONNECTED: ...`: tell me in one line that I am connected, as who, and how many jobs are there.
   - `REFUSED: ...`: tell me the reason in plain words and what to do (usually: click **Connect my tools** again, then say done). Do not retry more than twice; after that tell me to ask the person who onboarded me.
   - If it also prints a line starting `NOTE:` about older settings (`PLATFORM_*` user environment variables), go to OLD SETTINGS below.

5. DICE. Only if the folder `../dice-auto-apply` exists: run `python Tools/dice_apply.py doctor` from that folder (`python3` on a Mac) and tell me in one or two lines whether it is fine or what it needs. If it does not exist, skip this and say nothing about it.

6. FINISH. Run `python Tools/setup_check.py` and tell me in one line that my tracker is now on the portal and jobs arrive there from the job feed (use /get-jobs only if I am still on Excel). Remind me that the portal replaces "Start Tracker Viewer".

OLD SETTINGS. Tell me in plain words that my older settings (the `PLATFORM_URL`, `PLATFORM_CLIENT_ID`, `PLATFORM_CLIENT_SECRET` and `PLATFORM_KEY` user variables) are still in use and win over this connection, and offer to remove them. Only on my yes:
   - Windows: run `[Environment]::SetEnvironmentVariable('PLATFORM_URL',$null,'User')` and the same for `PLATFORM_CLIENT_ID`, `PLATFORM_CLIENT_SECRET` and `PLATFORM_KEY`.
   - Mac: they live in my shell profile (`~/.zshrc` or `~/.bash_profile`). Do not edit it; tell me which lines to remove (the ones that set those four names), and wait for me.
   The stored connection is read fresh, so I do not need to connect again. Tell me that Claude Desktop needs a restart only if a later command still uses the old settings.
   On my no, leave them and tell me they will keep winning until they are removed.

GOING BACK. Only on my clear yes: run `python Tools/setup_check.py --disconnect` and tell me its result (DISCONNECTED, or the REFUSED reason in plain words). Going back to Excel also needs the owner's export of my tracker and `platform.json` deleted in this folder (the README's "Database mode" says how); tell me to ask the person who onboarded me, and do not delete anything myself without my yes.
