import os
import re
import subprocess
import threading
from slack_bolt import App
from slack_bolt.adapter.socket_mode import SocketModeHandler

SLACK_BOT_TOKEN = os.environ["SLACK_BOT_TOKEN"]
SLACK_APP_TOKEN = os.environ["SLACK_APP_TOKEN"]

app = App(token=SLACK_BOT_TOKEN)

SLACK_MAX_LENGTH = 3000


def run_claude(prompt: str) -> str:
    try:
        result = subprocess.run(
            ["claude", "-p", "--dangerously-skip-permissions", prompt],
            capture_output=True,
            text=True,
            timeout=300,
        )
        output = result.stdout.strip()
        if not output and result.returncode != 0:
            return f"Error (exit {result.returncode}): {result.stderr.strip()}"
        return output or "(no output)"
    except subprocess.TimeoutExpired:
        return "Request timed out after 5 minutes."
    except FileNotFoundError:
        return "Error: `claude` binary not found in PATH."
    except Exception as e:
        return f"Unexpected error: {e}"


def split_message(text: str, max_len: int = SLACK_MAX_LENGTH) -> list[str]:
    """Split long messages into chunks that fit Slack's limit."""
    if len(text) <= max_len:
        return [text]
    chunks = []
    while text:
        chunks.append(text[:max_len])
        text = text[max_len:]
    return chunks


def handle_in_thread(event, client):
    text = event.get("text", "")
    # Strip all @mentions from the start
    prompt = re.sub(r"<@[A-Z0-9]+>", "", text).strip()
    if not prompt:
        prompt = "(no prompt given)"

    channel = event["channel"]
    # Reply in-thread to the original message
    thread_ts = event.get("thread_ts") or event["ts"]

    # Post a placeholder so the user knows we're working
    thinking = client.chat_postMessage(
        channel=channel,
        thread_ts=thread_ts,
        text=":hourglass_flowing_sand: Running Claude...",
    )

    response = run_claude(prompt)
    chunks = split_message(response)

    # Update the placeholder with the first chunk
    client.chat_update(
        channel=channel,
        ts=thinking["ts"],
        text=chunks[0],
    )

    # Post any overflow chunks as follow-ups in the same thread
    for chunk in chunks[1:]:
        client.chat_postMessage(
            channel=channel,
            thread_ts=thread_ts,
            text=chunk,
        )


@app.event("app_mention")
def on_mention(event, client):
    # Run in a background thread so the ack returns immediately
    t = threading.Thread(target=handle_in_thread, args=(event, client), daemon=True)
    t.start()


if __name__ == "__main__":
    print("Starting Slack bot in Socket Mode...")
    handler = SocketModeHandler(app, SLACK_APP_TOKEN)
    handler.start()
