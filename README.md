# Google ADK + Google Workspace CLI (Simple)

This project runs one ADK agent that calls `gws` directly (no MCP).

## Medium Quick Setup

https://medium.com/@krittametchuwongworaphinit/google-workspace-cli-x-google-adk-d9b0668753ef

## Tools Included

- `list_upcoming_calendar_events(max_results=10)`
- `list_recent_drive_files(max_results=10)`
- `list_unread_gmail(max_results=10)`
- `create_gmail_draft(to, subject, body, cc="", bcc="", is_html=False, confirmed=False)`
- `send_gmail_message(to, subject, body, cc="", bcc="", is_html=False, confirmed=False)`
- `send_gmail_draft(draft_id, confirmed=False)`
- `list_chat_spaces(max_results=20)`
- `list_chat_messages(space, max_results=20)`
- `list_chat_space_members(space, max_results=20)`
- `list_direct_message_contacts(max_spaces=20)`
- `find_or_create_direct_message_space(user_identifier)`
- `send_chat_message(space, text, confirmed=False)`
- `send_chat_message_to_user(user_identifier, text, confirmed=False)`
- `run_gws(args)` for everything else

## Quick Start

1. Install and auth `gws`:

```bash
gws --version
gws auth setup
gws auth login -s drive,gmail,sheets,calendar,docs,chat,tasks
```

2. Create venv and install deps:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

3. Configure env:

```bash
cp .env.example .env
# set GOOGLE_API_KEY in .env
```

4. Run:

```bash
.venv/bin/adk run gws_adk_agent
```

or Web UI:

```bash
.venv/bin/adk web .
```

## Example Prompts

- `What is on my calendar today?`
- `Show my next 5 calendar events`
- `List my recent Drive files`
- `Show unread emails`
- `Draft an email to jitta@your-domain.com with subject "Status Update"`
- `Send an email to jitta@your-domain.com subject "Test" body "Hello"` (agent should ask confirmation first)
- `List my Google Chat spaces`
- `Show latest messages in space spaces/AAAA...`
- `Send "hello team" to space spaces/AAAA...` (agent should ask confirmation first)
- `Send "hi" to jitta@your-domain.com in Chat`
- `List my direct message contacts`

## Troubleshooting

- If greeting works but task queries fail, check `GOOGLE_API_KEY` and internet.
- If tool calls fail, run `gws auth status`.
- If email draft/send fails with scope errors, re-run:
  `gws auth login -s drive,gmail,sheets,calendar,docs,chat,tasks`
- Chat DM tools now require recipient email address (name lookup is disabled).
- If commands timeout, increase `GWS_TIMEOUT_SEC` in `.env`.
