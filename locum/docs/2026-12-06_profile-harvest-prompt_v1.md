# A prompt for gathering your work profile

Version 1, 6 December 2026.

The assistant's rules and tests are only as good as what is known about how you work. A session that builds this kit cannot read your Claude chats, Projects, Cowork or Claude Code history. This prompt asks Claude, in each of those places, to describe how you use it, in a fixed format with nothing identifiable in it. You bring the reports back, and they become three things: your private profile (`prompt/profile.local.md`, which never leaves your Mac), new test cases, and new skills.

## How to use it

1. **Main chat.** Open a new chat on claude.ai, outside any Project, and paste the prompt below.
2. **Each Project you use for work.** Open a new chat inside the Project and paste the same prompt. Chats inside a Project can only be searched from inside it, so this takes one run per Project.
3. **Cowork and Claude Code.** Paste the same prompt there. These may have no chat history to search; the prompt tells Claude to use what it can reach and say what it could not.
4. Read each report before you pass it on. Delete anything you would not want in a document. The report is designed to contain no names or patient details, but you are the check.
5. Paste the reports into the session that maintains this kit, or keep them in `journal/` (which is not published).

If someone else shares your account, the prompt tells Claude to leave their chats out. Check the "excluded" count in section 1 looks right.

## The prompt

```
I am building a private profile of how I use Claude, to configure an AI assistant that
runs on my own computer. Study my conversations and report back in the fixed format below.
The report will be pasted into another session, so it must stand alone and contain nothing
that identifies a person or an organisation.

SCOPE
- Cover my conversations from the last 90 days in this place only (this Project if we are
  in one; otherwise chats outside Projects; otherwise whatever history, memory or project
  notes you can reach here). Use your past-conversation search and recent-chats tools if you
  have them. If you have none, say so in section 1 and tag every finding [S].
- Another person may share this account and identifies themselves at the start of their
  chats. Leave their chats out completely and tell me how many you left out.
- Tell me the date range and the number of conversations you actually read.

HOW TO READ
- Summaries and titles often get wrong who corrected whom. For anything about corrections,
  friction or preferences, open the conversation and read the turns.
- Tag every finding: [T] if you read the turns yourself, [S] if you saw only a summary or
  title, [P] if it comes from project instructions, memory or saved preferences.
- Count, do not characterise: "7 of 40 conversations", not "often".
- Quote my own words only where they show a preference or a correction: at most 15 words
  per quote and at most 12 quotes in the whole report.

PRIVACY
- No patient details of any kind, however general they seem.
- No names of people, teams, employers, hospitals, places or products of mine. Write "a
  colleague", "my unit", "a regional network", "a family member".
- No email addresses, phone numbers, links, file names or folder paths.
- Topics are fine at this level: "immunosuppression dosing questions", "business case for a
  specialist nurse post", "German grammar practice".
- If you are unsure whether something could identify someone, leave it out.

REPORT FORMAT (these ten headings, in this order, under 900 words in total)
1. Coverage: where this was run (main chat / a Project, described generically, e.g. "Project:
   clinical guidance" / Cowork / Claude Code); date range; conversations read; conversations
   left out; which search or history tools you had.
2. Task mix: a table of task type, count and share. Six to ten rows.
3. How I ask: typical length of my requests; how often I paste material in and what kind
   (paper, abstract, email, draft, data, screenshot); how often I attach files and their
   typical size in pages or words; how often a task runs over several sessions.
4. What I ask for back: output types with counts (answer in chat, document, table, email,
   slide deck, code, diagram, prompt), usual length, and file formats.
5. Corrections I made, most frequent first, at most 10. Each on one line as:
   what the assistant did -> what I wanted instead -> count -> tag.
6. Things I rejected or told it to stop doing, at most 8, same one-line form.
7. Standing rules I state or rely on: style, sourcing, structure, tone for different readers.
   At most 12, one line each, tagged.
8. Tools and sources: which connectors or tools were used (literature search, web search,
   files, calendar, code execution, others), what for, and counts. Note any I asked for that
   were not available.
9. Where the assistant was most useful, judged only by evidence that I said so, reused the
   output or built on it. At most 5.
10. Could not see: anything out of reach (other Projects, other apps, older conversations),
    and anything that looked cut short.

RULES FOR YOU
- Do not guess to fill a section. Write "no evidence" where there is none.
- Do not recommend anything or draw conclusions. I want observations only.
- Before you finish, read the report once more for anything that could identify a person or
  an organisation, and remove it.
```

## What happens to the reports

| Section of the report | What it becomes in the kit |
|---|---|
| 2, 3, 4 (task mix, how you ask, what you ask for) | The "regular work" lines of your private profile; which skills are worth writing; how large the context window needs to be |
| 5, 6 (corrections and rejections) | New test cases, split between train and holdout, each proved to tell a good answer from a bad one before it is installed |
| 7 (standing rules) | Checked against the core rules; anything missing is added as a rule with a test |
| 8 (tools) | Which look-ups are worth adding after PubMed |
| 9, 10 | Where to expect the local assistant to fall short of what you are used to |
