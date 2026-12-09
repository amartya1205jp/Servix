# Servix — AI Development Logs

This directory contains the exported AI development sessions used to build Servix during the Trackaroo AI Engineer Internship Round 2 assignment. They are provided for development-process transparency: they show how AI tools were directed, what was asked, what was done, and how results were checked.

## What is included

| File | What it is |
|---|---|
| `servix-development-session.txt` | Part 1. A genuine, unedited export of the Claude Code session (Claude Opus 5.5), made with Claude Code's `/export` command at 17:12 IST on 9 Dec 2026. It runs from the first assignment prompt through the product-polish step (Step 4b in `docs/PLAN.md`). |
| `servix-development-session-part-2.txt` | Part 2. The rest of the same Claude Code session, from 17:16 IST on 9 Dec to 02:25 IST on 10 Dec 2026. |

Both parts come from **one** Claude Code session (one project, one working directory). No other sessions are included.

**Part 2 covers:**
- Trackaroo's scope clarification;
- pre-deployment hardening (cross-provider failover, browser-test stability, the Makefile);
- the dark cockpit redesigns and the branded loading experience;
- manual test scenarios, appointment advice, honest service-manager marking and the sales follow-up workflow;
- submission preparation (`results.json`, `DECISIONS.md`, metric consistency, security audits, repository cleanup);
- the README rewrite;
- publishing to GitHub with an independent history;
- the Railway environment audit and Vercel configuration;
- the final production UI polish.

**How part 2 was produced.** `/export` is a command only the developer can run at the Claude Code prompt, so part 2 was rendered by a small script from the session's own local transcript (the JSONL file Claude Code keeps for the session). Nothing was written by hand or invented:
- **Included in full:** the developer's prompts and the assistant's replies.
- **Shortened:** tool calls (the command or file name and its first lines) and tool results (the first 25 lines). Files written in full are not repeated, because they are in the repository.
- **Omitted:** screenshots the assistant viewed, internal reasoning blocks, and Claude Code's system notes, which contain local memory and account context.
- **Labelled:** the context summaries that Claude Code inserted when the conversation was compacted are included as such.
- **Where it ends:** the file stops at the moment it was generated, during the final documentation task. The last steps of that task, committing and pushing these logs, are therefore not in it.

**Not covered by any log.** Some work was done by the developer directly, outside the AI session: creating the Railway services and entering their settings and secrets, connecting and deploying the Vercel project, managing GitHub collaborators, and manually testing the production site at https://servix-lake.vercel.app/. The session shows the configuration audits and code changes that supported these steps, not the dashboard actions themselves.

## Tools used

### Claude Code — Claude Opus 5.5
The primary AI-assisted development tool; its session is the export above.

Used for:
- Repository exploration and architecture planning.
- Backend and AI agent implementation.
- LLM provider integration and model routing.
- Reliability and concurrency engineering.
- Frontend implementation.
- Automated testing, debugging and refinement.
- Documentation, security audits, Git publishing and deployment configuration.

### ChatGPT — GPT-6
Used alongside Claude Code, outside this repository, for:
- Architectural discussions and technical planning.
- Preparing and refining implementation instructions.
- Reviewing Claude Code implementation reports.
- Evaluating architectural trade-offs and identifying potential issues.
- Product design and user-experience discussions.

**No ChatGPT conversation transcript is included in this directory.** Many of the detailed instructions visible in the Claude Code logs were prepared with ChatGPT's help before being given to Claude Code.

## Human oversight

The candidate directed the development process, reviewed implementation plans, made product and architectural decisions, tested the application and evaluated proposed changes.

AI-generated code and implementation decisions were reviewed iteratively rather than accepted without consideration.

## Privacy

Both files were checked before inclusion and contain no API keys, tokens or other credentials.

- **Part 1:** genuine and unedited, so it is not masked. Its phone numbers and vehicle registration numbers all come from the synthetic sample data supplied with the assignment, or are made-up values used in tests, such as the masking test number 9812345678. No real customer data is involved.
- **Part 2:** email addresses, a local account number and the local home path are redacted. Phone numbers and vehicle registration numbers from the synthetic sample data are masked the same way the Servix cockpit masks them, for example ••••••3132 and KA51••53.
