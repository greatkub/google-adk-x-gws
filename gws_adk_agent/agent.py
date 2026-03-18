from __future__ import annotations

import base64
import json
import os
import shlex
import subprocess
from typing import Any
from datetime import datetime, timezone
from email.message import EmailMessage

from dotenv import load_dotenv
from google.adk.agents import Agent

load_dotenv()

MODEL = os.getenv("ADK_MODEL", "gemini-2.5-flash")
GWS_CMD = os.getenv("GWS_CMD", "gws")
GWS_TIMEOUT_SEC = int(os.getenv("GWS_TIMEOUT_SEC", "30"))


def _run_gws(args: list[str]) -> str:
    """Run `gws ...` and return stdout (or a readable error string)."""
    argv = [GWS_CMD, *args]
    try:
        result = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            timeout=GWS_TIMEOUT_SEC,
        )
    except FileNotFoundError:
        return (
            f"ERROR: '{GWS_CMD}' not found. "
            "Install gws and ensure it is available in PATH."
        )
    except subprocess.TimeoutExpired:
        return f"ERROR: gws timed out after {GWS_TIMEOUT_SEC}s"

    if result.returncode != 0:
        err = result.stderr.strip() or f"Exit code {result.returncode}"
        return f"ERROR: {err}\nCommand: {' '.join(argv)}"

    out = result.stdout.strip()
    return out if out else "OK (no output)"


def _run_gws_json(args: list[str]) -> tuple[dict[str, Any] | None, str | None]:
    """Run gws and parse JSON output."""
    raw = _run_gws(args)
    if raw.startswith("ERROR:"):
        return None, raw
    try:
        return json.loads(raw), None
    except json.JSONDecodeError:
        return None, f"ERROR: Expected JSON response but got:\n{raw}"


def _looks_like_scope_error(msg: str) -> bool:
    """Return True when gws/API error text indicates missing OAuth scopes."""
    lower = msg.lower()
    return (
        "insufficient authentication scopes" in lower
        or "request had insufficient authentication scopes" in lower
        or ("permission_denied" in lower and "scope" in lower)
        or ("code\": 403" in lower and "scope" in lower)
    )


def list_upcoming_calendar_events(max_results: int = 10) -> str:
    """List upcoming events from the primary calendar."""
    capped = max(1, min(max_results, 50))
    params = {
        "calendarId": "primary",
        "singleEvents": True,
        "orderBy": "startTime",
        "maxResults": capped,
        "timeMin": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    }
    return _run_gws(["calendar", "events", "list", "--params", json.dumps(params)])


def list_recent_drive_files(max_results: int = 10) -> str:
    """List recently modified Drive files."""
    capped = max(1, min(max_results, 50))
    params = {
        "pageSize": capped,
        "orderBy": "modifiedTime desc",
        "fields": "files(id,name,mimeType,modifiedTime,webViewLink)",
    }
    return _run_gws(["drive", "files", "list", "--params", json.dumps(params)])


def list_unread_gmail(max_results: int = 10) -> str:
    """List unread Gmail messages."""
    capped = max(1, min(max_results, 50))
    params = {"userId": "me", "q": "is:unread", "maxResults": capped}
    return _run_gws(["gmail", "users", "messages", "list", "--params", json.dumps(params)])


def _encode_gmail_message_raw(
    to: str,
    subject: str,
    body: str,
    cc: str = "",
    bcc: str = "",
    is_html: bool = False,
) -> str:
    """Build RFC822 message and return Gmail-compatible base64url string."""
    message = EmailMessage()
    message["To"] = to
    message["Subject"] = subject
    if cc.strip():
        message["Cc"] = cc.strip()
    if bcc.strip():
        message["Bcc"] = bcc.strip()

    if is_html:
        message.set_content("This message contains HTML content.")
        message.add_alternative(body, subtype="html")
    else:
        message.set_content(body)

    return base64.urlsafe_b64encode(message.as_bytes()).decode("utf-8")


def create_gmail_draft(
    to: str,
    subject: str,
    body: str,
    cc: str = "",
    bcc: str = "",
    is_html: bool = False,
    confirmed: bool = False,
) -> str:
    """Create a Gmail draft message."""
    if not confirmed:
        return (
            "CONFIRMATION_REQUIRED: Ask user to confirm creating this email draft. "
            "Call again with confirmed=true once user approves."
        )

    raw_message = _encode_gmail_message_raw(
        to=to,
        subject=subject,
        body=body,
        cc=cc,
        bcc=bcc,
        is_html=is_html,
    )
    draft_body = {"message": {"raw": raw_message}}
    result = _run_gws(
        [
            "gmail",
            "users",
            "drafts",
            "create",
            "--params",
            json.dumps({"userId": "me"}),
            "--json",
            json.dumps(draft_body),
        ]
    )
    if result.startswith("ERROR:") and _looks_like_scope_error(result):
        return (
            "MISSING_GMAIL_WRITE_SCOPES: Creating drafts needs gmail compose/modify scope. "
            "Re-auth with Gmail service enabled, then retry.\n"
            "Suggested command: gws auth login -s drive,gmail,sheets,calendar,docs,chat,tasks\n\n"
            f"Original error:\n{result}"
        )
    return result


def send_gmail_message(
    to: str,
    subject: str,
    body: str,
    cc: str = "",
    bcc: str = "",
    is_html: bool = False,
    confirmed: bool = False,
) -> str:
    """Send a Gmail message."""
    if not confirmed:
        return (
            "CONFIRMATION_REQUIRED: Ask user to confirm sending this email. "
            "Call again with confirmed=true once user approves."
        )

    args = ["gmail", "+send", "--to", to, "--subject", subject, "--body", body]
    if cc.strip():
        args.extend(["--cc", cc.strip()])
    if bcc.strip():
        args.extend(["--bcc", bcc.strip()])
    if is_html:
        args.append("--html")

    result = _run_gws(args)
    if result.startswith("ERROR:") and _looks_like_scope_error(result):
        return (
            "MISSING_GMAIL_WRITE_SCOPES: Sending email needs gmail send/compose scope. "
            "Re-auth with Gmail service enabled, then retry.\n"
            "Suggested command: gws auth login -s drive,gmail,sheets,calendar,docs,chat,tasks\n\n"
            f"Original error:\n{result}"
        )
    return result


def send_gmail_draft(draft_id: str, confirmed: bool = False) -> str:
    """Send an existing Gmail draft by draft id."""
    if not confirmed:
        return (
            "CONFIRMATION_REQUIRED: Ask user to confirm sending this draft email. "
            "Call again with confirmed=true once user approves."
        )

    body = {"id": draft_id}
    result = _run_gws(
        [
            "gmail",
            "users",
            "drafts",
            "send",
            "--params",
            json.dumps({"userId": "me"}),
            "--json",
            json.dumps(body),
        ]
    )
    if result.startswith("ERROR:") and _looks_like_scope_error(result):
        return (
            "MISSING_GMAIL_WRITE_SCOPES: Sending drafts needs gmail compose/modify scope. "
            "Re-auth with Gmail service enabled, then retry.\n"
            "Suggested command: gws auth login -s drive,gmail,sheets,calendar,docs,chat,tasks\n\n"
            f"Original error:\n{result}"
        )
    return result


def list_chat_spaces(max_results: int = 20) -> str:
    """List Google Chat spaces (rooms/DM threads) visible to the user."""
    capped = max(1, min(max_results, 100))
    params = {"pageSize": capped}
    return _run_gws(["chat", "spaces", "list", "--params", json.dumps(params)])


def list_chat_messages(space: str, max_results: int = 20) -> str:
    """List recent messages in a Chat space.

    `space` can be either `spaces/AAAA...` or just the id part.
    """
    capped = max(1, min(max_results, 100))
    parent = space if space.startswith("spaces/") else f"spaces/{space}"
    params = {"parent": parent, "pageSize": capped}
    return _run_gws(["chat", "spaces", "messages", "list", "--params", json.dumps(params)])


def list_chat_space_members(space: str, max_results: int = 20) -> str:
    """List members in a Chat space (human and bot)."""
    capped = max(1, min(max_results, 200))
    parent = space if space.startswith("spaces/") else f"spaces/{space}"
    params = {"parent": parent, "pageSize": capped}
    return _run_gws(["chat", "spaces", "members", "list", "--params", json.dumps(params)])


def find_or_create_direct_message_space(user_identifier: str) -> str:
    """Find or create a direct message space by recipient email."""
    resolved_email = user_identifier.strip()
    if "@" not in resolved_email:
        return (
            "ERROR: Recipient must be an email address (for example user@company.com). "
            "Name lookup is disabled."
        )

    # Try existing DM first.
    find_params = {"name": f"users/{resolved_email}"}
    dm_payload, dm_err = _run_gws_json(
        ["chat", "spaces", "findDirectMessage", "--params", json.dumps(find_params)]
    )
    if dm_payload and dm_payload.get("name"):
        return json.dumps(
            {
                "resolvedEmail": resolved_email,
                "space": dm_payload.get("name"),
                "spaceUri": dm_payload.get("spaceUri"),
                "created": False,
            },
            indent=2,
        )

    if dm_err and "404" not in dm_err and "NOT_FOUND" not in dm_err:
        return dm_err

    # Create DM if none exists.
    setup_body = {
        "space": {"spaceType": "DIRECT_MESSAGE", "singleUserBotDm": False},
        "memberships": [{"member": {"name": f"users/{resolved_email}", "type": "HUMAN"}}],
    }
    setup_payload, setup_err = _run_gws_json(["chat", "spaces", "setup", "--json", json.dumps(setup_body)])
    if setup_err:
        return setup_err

    return json.dumps(
        {
            "resolvedEmail": resolved_email,
            "space": setup_payload.get("name"),
            "spaceUri": setup_payload.get("spaceUri"),
            "created": True,
        },
        indent=2,
    )


def list_direct_message_contacts(max_spaces: int = 20) -> str:
    """List DM spaces and include member identity fields when available."""
    capped = max(1, min(max_spaces, 50))
    params = {"pageSize": capped, "filter": 'space_type = "DIRECT_MESSAGE"'}
    spaces_payload, spaces_err = _run_gws_json(["chat", "spaces", "list", "--params", json.dumps(params)])
    if spaces_err:
        return spaces_err

    results: list[dict[str, Any]] = []
    for space in spaces_payload.get("spaces", []):
        space_name = space.get("name", "")
        item: dict[str, Any] = {
            "space": space_name,
            "spaceUri": space.get("spaceUri"),
            "displayName": space.get("displayName"),
        }

        members_payload, members_err = _run_gws_json(
            [
                "chat",
                "spaces",
                "members",
                "list",
                "--params",
                json.dumps({"parent": space_name, "pageSize": 20, "filter": 'member.type = "HUMAN"'}),
            ]
        )
        if members_err:
            item["membersError"] = members_err
        else:
            members: list[dict[str, Any]] = []
            for membership in members_payload.get("memberships", []):
                member = membership.get("member", {})
                user_ref = member.get("name")
                email_hint = ""
                if isinstance(user_ref, str) and user_ref.startswith("users/"):
                    candidate = user_ref.split("/", 1)[1]
                    if "@" in candidate:
                        email_hint = candidate
                members.append(
                    {
                        "name": member.get("displayName"),
                        "userRef": user_ref,
                        "emailHint": email_hint or None,
                        "type": member.get("type"),
                    }
                )
            item["members"] = members

        results.append(item)

    return json.dumps({"directMessages": results}, indent=2)


def send_chat_message(space: str, text: str, confirmed: bool = False) -> str:
    """Send a Google Chat message.

    Set `confirmed=True` only after the user has explicitly confirmed send.
    """
    if not confirmed:
        return (
            "CONFIRMATION_REQUIRED: Ask user to confirm sending this Chat message. "
            "Call again with confirmed=true once user approves."
        )

    space_id = space if space.startswith("spaces/") else f"spaces/{space}"
    return _run_gws(["chat", "+send", "--space", space_id, "--text", text])


def send_chat_message_to_user(user_identifier: str, text: str, confirmed: bool = False) -> str:
    """Send Chat DM by recipient email (auto-resolves to DM space)."""
    if not confirmed:
        return (
            "CONFIRMATION_REQUIRED: Ask user to confirm sending this direct message. "
            "Call again with confirmed=true once user approves."
        )

    dm_info_raw = find_or_create_direct_message_space(user_identifier)
    if dm_info_raw.startswith("ERROR:"):
        return dm_info_raw

    try:
        dm_info = json.loads(dm_info_raw)
    except json.JSONDecodeError:
        return f"ERROR: Could not parse DM resolution response:\n{dm_info_raw}"

    space = dm_info.get("space")
    if not space:
        return f"ERROR: DM space not found in response:\n{dm_info_raw}"

    send_result = _run_gws(["chat", "+send", "--space", space, "--text", text])
    if send_result.startswith("ERROR:"):
        return send_result

    return json.dumps(
        {
            "sent": True,
            "resolvedEmail": dm_info.get("resolvedEmail"),
            "space": space,
            "spaceUri": dm_info.get("spaceUri"),
            "messageResult": send_result,
        },
        indent=2,
    )


def run_gws(args: str) -> str:
    """Run any gws command by passing everything after `gws`."""
    return _run_gws(shlex.split(args))


root_agent = Agent(
    name="gws_assistant",
    model=MODEL,
    instruction=(
        "You are a Google Workspace assistant.\n"
        "Use tools for real data.\n"
        "- For calendar requests, use list_upcoming_calendar_events.\n"
        "- For recent Drive files, use list_recent_drive_files.\n"
        "- For unread email, use list_unread_gmail.\n"
        "- To draft an email, use create_gmail_draft with confirmed=true only "
        "after user approval.\n"
        "- To send a new email, use send_gmail_message with confirmed=true only "
        "after user approval.\n"
        "- To send an existing draft, use send_gmail_draft with confirmed=true only "
        "after user approval.\n"
        "- For Chat spaces, use list_chat_spaces.\n"
        "- For Chat messages in a space, use list_chat_messages.\n"
        "- To map DM spaces to people, use list_direct_message_contacts.\n"
        "- To resolve DM space, use find_or_create_direct_message_space with recipient email.\n"
        "- To send Chat messages, use send_chat_message with confirmed=true only "
        "after user approval.\n"
        "- To send Chat DM by recipient email directly, use "
        "send_chat_message_to_user with confirmed=true only after user approval.\n"
        "- If you get MISSING_GMAIL_WRITE_SCOPES, ask user to re-auth with "
        "gmail service included.\n"
        "- For anything else, use run_gws with valid gws CLI arguments.\n"
        "Before write/delete/send actions, ask for confirmation.\n"
        "If a tool returns ERROR, explain the cause and next fix clearly."
    ),
    tools=[
        list_upcoming_calendar_events,
        list_recent_drive_files,
        list_unread_gmail,
        create_gmail_draft,
        send_gmail_message,
        send_gmail_draft,
        list_chat_spaces,
        list_chat_messages,
        list_chat_space_members,
        list_direct_message_contacts,
        find_or_create_direct_message_space,
        send_chat_message,
        send_chat_message_to_user,
        run_gws,
    ],
)
