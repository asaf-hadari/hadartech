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
    subject = f"{L['summary']}: {title} ({meeting_date})"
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
<h2>{e(subject)}</h2>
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
    def __init__(self, settings: Settings, http: httpx.Client | None = None, graph_auth=None):
        self.s = settings
        self._http = http
        self._graph_auth = graph_auth

    def send(self, to: str, subject: str, text: str, body_html: str,
             attachments: list[OutputFile] = ()) -> None:
        backend = self.s.mail_backend
        if backend == "console":
            log.info("EMAIL to=%s subject=%s\n%s", to, subject, text)
        elif backend == "smtp":
            self._send_smtp(to, subject, text, body_html, attachments)
        elif backend == "graph":
            self._send_graph(to, subject, body_html, attachments)

    def _send_smtp(self, to, subject, text, body_html, attachments) -> None:
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = self.s.mail_from, to, subject
        msg.set_content(text)
        msg.add_alternative(body_html, subtype="html")
        for a in attachments:
            main, _, sub = a.mime.partition("/")
            msg.add_attachment(a.content, maintype=main, subtype=sub, filename=a.name)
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
        auth = self._graph_auth or GraphAuth(self.s.ms_tenant_id, self.s.ms_client_id, self.s.ms_client_secret, http)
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
