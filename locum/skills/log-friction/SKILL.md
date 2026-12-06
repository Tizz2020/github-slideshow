---
name: log-friction
description: Record something the assistant got wrong so the improvement loop can learn from it. Use when the user corrects you, repeats an instruction they have given before, says "make that stick", or asks for a retro at the end of a session.
---

# Log friction

When the user corrects you or has to repeat themselves, the correction is worth more than the apology. Record it so that it becomes a test.

1. Write one sentence that states the general mistake, not the specific content. Good: "Gave a relative risk reduction without the absolute figures when summarising a trial." Bad: "Got the empagliflozin summary wrong."
2. Leave out anything that could identify a patient or a colleague.
3. Show the sentence to the user and ask if it captures the problem.
4. When they agree, record it by running this command, with the path to the Locum folder if you are not in it:

   ```
   ./locum friction add "the sentence"
   ```

5. Tell the user it is logged, and that `./locum friction to-eval` will turn it into a test and `./locum improve` will then try to fix it.

For an end-of-session retro, look back over the conversation for every correction or repeated instruction, and propose at most three notes, most important first. Do not log anything the user has not approved.
