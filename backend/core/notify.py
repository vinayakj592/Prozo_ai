"""
Digest delivery for Case 3 — two free real channels, both optional:

Slack:  set SLACK_WEBHOOK_URL (Slack -> Apps -> Incoming Webhooks, free).
Email:  set SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASS (e.g. Gmail app
        password — free), optional SMTP_FROM.

If neither is configured the UI still shows the digest preview and says so.
"""
import os
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

import requests


def channels_available():
    return {
        "slack": bool(os.environ.get("SLACK_WEBHOOK_URL")),
        "email": bool(os.environ.get("SMTP_HOST") and os.environ.get("SMTP_USER")
                      and os.environ.get("SMTP_PASS")),
    }


def send_slack(text):
    url = os.environ.get("SLACK_WEBHOOK_URL")
    if not url:
        return False, "SLACK_WEBHOOK_URL not configured"
    resp = requests.post(url, json={"text": text}, timeout=15)
    if resp.status_code == 200:
        return True, "Sent to Slack"
    return False, f"Slack returned {resp.status_code}: {resp.text[:200]}"


def send_email(to_addr, subject, html_body, text_body):
    host = os.environ.get("SMTP_HOST")
    user = os.environ.get("SMTP_USER")
    password = os.environ.get("SMTP_PASS")
    if not (host and user and password):
        return False, "SMTP_HOST/SMTP_USER/SMTP_PASS not configured"
    port = int(os.environ.get("SMTP_PORT", "587"))

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = os.environ.get("SMTP_FROM", user)
    msg["To"] = to_addr
    msg.attach(MIMEText(text_body, "plain"))
    msg.attach(MIMEText(html_body, "html"))

    try:
        with smtplib.SMTP(host, port, timeout=30) as server:
            server.starttls()
            server.login(user, password)
            server.sendmail(msg["From"], [to_addr], msg.as_string())
        return True, f"Emailed to {to_addr}"
    except Exception as exc:
        return False, f"Email failed: {exc}"
