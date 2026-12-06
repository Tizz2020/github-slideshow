# If the internet is down

Locum is a backup that runs entirely on this Mac. This page is all you need to start it.

## Start it

1. Open the **Ollama** app from Applications. Its icon appears in the menu bar.
2. Open **Terminal** and type these two lines:

   ```
   cd ~/Documents/Projects/locum
   ./locum chat --no-lookups
   ```

3. Type your question. The first reply is slower while the model loads. Type `/exit` to finish.

If you would rather not use Terminal: open the Ollama app's window, choose the model **locum**, and type there.

For work on files and folders, and only if the `claude` command is installed on this Mac: `./locum code`. It behaves like Claude Code, on the local model, in its own separate profile.

## While you use it

- It is a smaller model than the one you normally use. It is slower, forgets sooner in a long conversation, and makes more mistakes. Check anything that matters.
- Offline there are no PubMed look-ups. Any reference, identifier or dose it gives is from memory and unchecked. It should say so itself.
- Patient-identifiable information on a personal laptop is still subject to your organisation's information governance rules.
- When you finish, quit Ollama from its menu-bar icon. That frees about 22 GB of memory at once; otherwise the model stays loaded for up to 30 minutes.

## What it leaves alone

Starting Locum in the ways above does not read or change the Claude desktop app, its sign-in, its permissions or its settings. Ollama is a separate app. `./locum code` keeps everything it needs in its own folder (`~/.locum`).

Two things described in the README would affect how Claude behaves on this Mac. A backup does not need either, so leave them alone:

- "Option 2" in the section "In the Claude desktop app" (third-party inference). It switches the whole desktop app to the local model.
- `./locum workspace`. It uses your normal Claude Code profile instead of a separate one.

## Set-up, once, while the internet works

A backup that has not been downloaded is not a backup. Do this now, not on the day you need it.

1. Install Ollama from <https://ollama.com/download> and open it once.
2. In Terminal: `cd ~/Documents/Projects/locum && ./install.sh`. It downloads 17.7 GB and builds the assistant.
3. Rehearse: turn Wi-Fi off, follow "Start it" above, ask it something, and turn Wi-Fi back on. Until this has worked once on this Mac, nothing here has been proved on a real model.

## Removing it

```
ollama rm locum
ollama rm qwen3.8:27b-q4_K_M
```

Then delete the `locum` folder and the hidden folder `~/.locum`, and uninstall Ollama if you no longer want it. Nothing else was installed.
