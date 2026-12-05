"""Email the summary to the person who ordered the transcription."""
from __future__ import annotations

import base64
import html
import logging
import smtplib
from email.message import EmailMessage

import httpx

from .config import Settings
from .documents import OutputFile, labels

log = logging.getLogger(__name__)


def render_email(job: dict, summary: dict, folder_link: str, participants: list[str],
                 meeting_date: str, lang: str) -> tuple[str, str, str]:
    """Return (subject, plain text, html)."""
    L = labels(lang)
    e = html.escape
    title = summary.get("title") or job.get("title") or ""
    # dd.mm.yyyy reads correctly inside right-to-left text; "(2026-12-07)" gets broken up by bidi.
    y, m, d = (meeting_date.split("-") + ["", ""])[:3]
    shown_date = f"{d}.{m}.{y}" if d else meeting_date
    subject = f"{L['summary']}: {title}, {shown_date}"
    direction = "rtl" if lang in ("he", "ar") else "ltr"
    folder_label = "לתיקיית התמלול" if lang == "he" else "Open transcript folder"

    rows = "".join(
        f"<tr><td>{i}</td><td>{e(a['task'])}</td><td>{e(a['owner'])}</td><td>{e(a['due'])}</td></tr>"
        for i, a in enumerate(summary.get("action_items") or [], 1)
    )
    actions = (f"<table border='1' cellpadding='6' style='border-collapse:collapse'>"
               f"<tr><th>#</th><th>{L['task']}</th><th>{L['owner']}</th><th>{L['due']}</th></tr>{rows}</table>"
               if rows else f"<p>{L['none']}</p>")
    decisions = "".join(f"<li>{e(d)}</li>" for d in summary.get("decisions") or []) or f"<li>{L['none']}</li>"
    open_q = "".join(f"<li>{e(q)}</li>" for q in summary.get("open_questions") or [])

    body_html = f"""<div dir="{direction}" style="font-family:Arial,sans-serif">
<h2>{e(L['summary'])}: {e(title)}</h2>
<p><b>{L['date']}:</b> <span dir="ltr" style="white-space:nowrap">{e(shown_date)}</span></p>
<p><b>{L['participants']}:</b> {e(', '.join(participants))}</p>
<p><a href="{e(folder_link)}" style="font-size:16px">📁 {folder_label}</a><br><small>{e(folder_link)}</small></p>
<h3>{L['exec']}</h3><p>{e(summary.get('executive_summary', ''))}</p>
<h3>{L['decisions']}</h3><ul>{decisions}</ul>
<h3>{L['actions']}</h3>{actions}
{f"<h3>{L['open']}</h3><ul>{open_q}</ul>" if open_q else ""}
{f"<h3>{L['next']}</h3><p>{e(summary['next_steps'])}</p>" if summary.get('next_steps') else ""}
</div>"""

    lines = [subject, "", f"{folder_label}: {folder_link}", "", L["exec"], summary.get("executive_summary", ""), "",
             L["actions"]]
    lines += [f"{i}. {a['task']} – {a['owner']} {a['due']}".rstrip()
              for i, a in enumerate(summary.get("action_items") or [], 1)] or [L["none"]]
    return subject, "\n".join(lines), body_html


def failure_email(job: dict, error: str) -> tuple[str, str, str]:
    subject = f"תמלול הישיבה נכשל: {job.get('title') or job['meeting_url']}"
    text = (f"לא הצלחנו להשלים את תמלול הישיבה.\nקישור: {job['meeting_url']}\nשגיאה: {error}\n"
            "אפשר לפנות לצוות ה-IT או לנסות שוב.")
    return subject, text, f"<div dir='rtl'><pre>{html.escape(text)}</pre></div>"


class Mailer:
    def __init__(self, settings: Settings, http: httpx.Client | None = None, auth=None):
        # auth: optional injected credentials object with .headers() (Graph or Google)
        self.s = settings
        self._http = http
        self._auth = auth

    def send(self, to: str, subject: str, text: str, body_html: str,
             attachments: list[OutputFile] = ()) -> None:
        backend = self.s.mail_backend
        if backend == "console":
            log.info("EMAIL to=%s subject=%s\n%s", to, subject, text)
        elif backend == "gmail":
            self._send_gmail(to, subject, text, body_html, attachments)
        elif backend == "smtp":
            self._send_smtp(to, subject, text, body_html, attachments)
        elif backend == "graph":
            self._send_graph(to, subject, body_html, attachments)

    def build_message(self, to, subject, text, body_html, attachments) -> EmailMessage:
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = self.s.mail_from, to, subject
        msg.set_content(text)
        msg.add_alternative(body_html, subtype="html")
        for a in attachments:
            main, _, sub = a.mime.partition("/")
            msg.add_attachment(a.content, maintype=main, subtype=sub, filename=a.name)
        return msg

    def _send_gmail(self, to, subject, text, body_html, attachments) -> None:
        """Google Workspace: service account with domain-wide delegation for the gmail.send
        scope, sending as MAIL_FROM (a real mailbox or group alias of that user).
        Personal account: sends from the account of GOOGLE_USER_TOKEN_FILE."""
        from .google_auth import GMAIL_SEND_SCOPE, google_credentials
        creds = self._auth or google_credentials(self.s, [GMAIL_SEND_SCOPE], self.s.mail_from)
        raw = base64.urlsafe_b64encode(
            self.build_message(to, subject, text, body_html, attachments).as_bytes()).decode()
        http = self._http or httpx.Client(timeout=60)
        r = http.post("https://gmail.googleapis.com/gmail/v1/users/me/messages/send",
                      headers=creds.headers(), json={"raw": raw})
        r.raise_for_status()

    def _send_smtp(self, to, subject, text, body_html, attachments) -> None:
        msg = self.build_message(to, subject, text, body_html, attachments)
        with smtplib.SMTP(self.s.smtp_host, self.s.smtp_port, timeout=60) as smtp:
            if self.s.smtp_starttls:
                smtp.starttls()
            if self.s.smtp_username:
                smtp.login(self.s.smtp_username, self.s.smtp_password)
            smtp.send_message(msg)

    def _send_graph(self, to, subject, body_html, attachments) -> None:
        """Microsoft 365: app permission Mail.Send; mail_from must be a real mailbox."""
        from .storage.sharepoint import GraphAuth, GRAPH
        http = self._http or httpx.Client(timeout=60)
        auth = self._auth or GraphAuth(self.s.ms_tenant_id, self.s.ms_client_id, self.s.ms_client_secret, http)
        payload = {
            "message": {
                "subject": subject,
                "body": {"contentType": "HTML", "content": body_html},
                "toRecipients": [{"emailAddress": {"address": to}}],
                "attachments": [{
                    "@odata.type": "#microsoft.graph.fileAttachment", "name": a.name,
                    "contentType": a.mime, "contentBytes": base64.b64encode(a.content).decode(),
                } for a in attachments],
            },
            "saveToSentItems": True,
        }
        r = http.post(f"{GRAPH}/users/{self.s.mail_from}/sendMail", headers=auth.headers(), json=payload)
        r.raise_for_status()
