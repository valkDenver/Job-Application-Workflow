---
description: Connect my tools to the online tracker (the portal) the person who onboarded me set up for me; also undo it
---

Connect this folder to my online tracker. Plain words, one step at a time, and wait for me where a step says so. Run every command from this folder (python3 instead of python on a Mac). Never ask me to paste the setup, a key or a password into this chat: the setup stays on my clipboard and the script reads it from there. Never print it, and never write it into a file.

If I said "disconnect" or "go back to Excel", go to GOING BACK at the end instead.

1. UPDATE. Run `git -C .. rev-parse --is-inside-work-tree` (do not ask me about hidden folders). If it does not print `true`, this is not a git clone: skip this step and say nothing about it. If it does, run `git pull` and tell me in one line what happened. If `git pull` fails, STOP here: tell me in one line what happened and what to do (close any open files in this folder and type /connect again, or ask the person who onboarded me), and do not run the connect command on a half-updated folder.

2. THE PORTAL. Ask me for the portal address from the welcome message I got from the person who onboarded me, then ask me to open it in my browser and sign in with my email. If I have no welcome message, tell me to ask them for it, and stop.

3. COPY. Tell me to click **Connect my tools** in the portal. It copies the setup for me, and the portal then says "Copied. Go back to Claude and say done." Wait until I say done. Do not ask me to paste anything here.

4. CONNECT. Run `python Tools/setup_check.py --connect` (`python3` on a Mac).
   - `CONNECTED: ...`: tell me in one line that I am connected, as who, and how many jobs are there.
   - `REFUSED: ...`: show me the reason in plain words and act on it by its text:
     - "Your Excel tracker changed after the move": tell me to ask the owner to import my tracker again, then stop.
     - "Your Excel tracker could not be found": nothing was switched. Ask me where my Excel tracker is (the .xlsx file), or tell me to start Google Drive and wait for it to sync; then run `python Tools/setup_check.py --connect --tracker "<path>"` (`python3` on a Mac). At most twice; after that stop and tell me to contact the owner.
     - Ends with "Click Connect my tools again, then say done." (the portal did not accept the setup: it is old or has expired): ask me to click **Connect my tools** again and say done, then run the command again. At most twice; after that stop and tell me to contact the owner.
     - "The clipboard does not hold your setup text": I copied something else; ask me to click **Connect my tools** again, then say done, and run the command again. At most twice; after that stop and tell me to contact the owner.
     - "Connecting from the clipboard is not supported on this system": stop; tell me the owner can set it up for me with environment variables.
     - Anything else: repeat the message to me in plain words and stop.
   - If it also prints a line starting `NOTE:` about older settings (`PLATFORM_*` user environment variables), go to OLD SETTINGS below.

5. DICE. Only if the folder `../dice-auto-apply` exists: run `python Tools/dice_apply.py doctor` from that folder (`python3` on a Mac) and tell me in one or two lines whether it is fine or what it needs. If it does not exist, skip this and say nothing about it.

6. FINISH. Run `python Tools/setup_check.py` and tell me in one line that my tracker is now on the portal and new jobs arrive there from the job feed on their own (no /get-jobs needed). Remind me to open the portal address from my welcome message instead of "Start Tracker Viewer".

OLD SETTINGS. Tell me in plain words that my older settings (the `PLATFORM_URL`, `PLATFORM_CLIENT_ID`, `PLATFORM_CLIENT_SECRET` and `PLATFORM_KEY` user variables) are no longer used, because this connection replaces them, and offer to remove them as a tidy-up. Only on my yes:
   - Windows: run `[Environment]::SetEnvironmentVariable('PLATFORM_URL',$null,'User')` and the same for `PLATFORM_CLIENT_ID`, `PLATFORM_CLIENT_SECRET` and `PLATFORM_KEY`.
   - Mac: they live in my shell profile (`~/.zshrc` or `~/.bash_profile`). Do not edit it; tell me which lines to remove (the ones that set those four names), and wait for me.
   No restart is needed for my tools; the connection is already in use. Then carry on with step 5. If I came here from /setup, tell me to say the setup line again to carry on.
   On my no, leave them; they are harmless.

GOING BACK. Only on my clear yes: run `python Tools/setup_check.py --disconnect` and tell me its result (DISCONNECTED, or the REFUSED reason in plain words). Going back to Excel also needs the owner's export of my tracker and `platform.json` deleted in this folder (the README's "Database mode" says how); tell me to ask the person who onboarded me, and do not delete anything myself without my yes.
