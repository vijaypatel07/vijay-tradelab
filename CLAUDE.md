# Project Working Rules

## Conversation logging (required)

- Record every user/assistant conversation for this repository in the repo-root file `.conversation`.
- Append a concise Markdown entry for each exchange: timestamp (Asia/Kolkata), the user's request, key actions/files changed, and the outcome.
- Never include secrets, API keys, passwords, tokens, or full `.env` contents in `.conversation`.
- `.conversation` MUST remain untracked: it is listed in `.gitignore` and must never be staged or committed. Do not delete or commit it.
- If `.conversation` does not exist, create it with a short header before appending.
