"""Builds the emails we send and takes apart the ones we get."""

import html
import re
from dataclasses import dataclass
from datetime import datetime
from email.headerregistry import Address
from email.message import EmailMessage, Message
from email.parser import BytesParser
from email.policy import SMTP, default
from email.utils import format_datetime, getaddresses, parseaddr
from hashlib import sha256

LONGEST_TEXT = 6_000
_FAILED_ID = re.compile(rb"(?im)^message-id:\s*(<[^<>\s]+>)")


@dataclass(frozen=True, slots=True)
class Outgoing:
    message_id: str
    from_name: str
    from_address: str
    to_name: str
    to_address: str
    subject: str
    body: str
    #: Earlier emails about the same invoice, oldest first, so mail apps show one conversation.
    references: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Incoming:
    message_id: str
    from_address: str
    subject: str
    #: Only what they wrote, without the quoted email underneath.
    text: str
    references: tuple[str, ...]
    #: Sent by a machine, such as an out of office reply.
    automatic: bool
    bounced: bool
    bulk: bool
    attachments: tuple[str, ...]


def build(email: Outgoing, sent_at: datetime) -> EmailMessage:
    message = EmailMessage(policy=SMTP)
    message["Message-ID"] = email.message_id
    message["Date"] = format_datetime(sent_at)
    message["From"] = str(Address(display_name=email.from_name, addr_spec=email.from_address))
    message["To"] = str(Address(display_name=email.to_name, addr_spec=email.to_address))
    message["Subject"] = email.subject
    # RFC 3834: tells other machines this is automatic, which prevents two robots answering each other.
    message["Auto-Submitted"] = "auto-generated"
    if email.references:
        message["In-Reply-To"] = email.references[-1]
        message["References"] = " ".join(email.references)
    message.set_content(email.body)
    return message


def parse(raw: bytes) -> Incoming:
    message = BytesParser(policy=default).parsebytes(raw)
    subject = _header(message, "Subject")
    _, sender = parseaddr(_header(message, "From"))
    sender = sender.lower()
    auto = _header(message, "Auto-Submitted").lower()
    content_type = message.get_content_type()
    bounced = sender.startswith(("mailer-daemon@", "postmaster@")) or (
        content_type == "multipart/report" and "delivery-status" in _header(message, "Content-Type").lower()
    )
    references = re.findall(r"<[^<>\s]+>", f"{_header(message, 'In-Reply-To')} {_header(message, 'References')}")
    if bounced:
        # A bounce carries the headers of the email that failed.
        references += [found.decode(errors="replace") for found in _FAILED_ID.findall(raw)]
    return Incoming(
        message_id=_header(message, "Message-ID").strip() or f"<{sha256(raw).hexdigest()[:32]}@no-id>",
        from_address=sender,
        subject=subject,
        text=strip_quoted(_text(message))[:LONGEST_TEXT],
        references=tuple(dict.fromkeys(references)),
        automatic=bool(auto and not auto.startswith("no")) or "X-Autoreply" in message or "X-Autorespond" in message,
        bounced=bounced,
        bulk="List-Unsubscribe" in message
        or _header(message, "Precedence").lower() in {"bulk", "list", "junk"}
        or bool(re.match(r"(no-?reply|do-?not-?reply|notifications?)@", sender)),
        attachments=tuple(part.get_filename() or "attachment" for part in message.walk() if _is_attachment(part)),
    )


def recipients(message: Message) -> list[str]:
    fields = [str(value) for name in ("Delivered-To", "To", "Cc") for value in message.get_all(name, [])]
    return [address.lower() for _, address in getaddresses(fields) if address]


def _header(message: Message, name: str) -> str:
    return " ".join(str(message.get(name, "")).split())


def _is_attachment(part: Message) -> bool:
    return part.get_content_disposition() == "attachment" or bool(
        part.get_filename() and not part.get_content_type().startswith("text/plain")
    )


def _text(message: EmailMessage) -> str:
    body = message.get_body(preferencelist=("plain", "html"))
    if body is None:
        return ""
    try:
        content = str(body.get_content())
    except LookupError, UnicodeDecodeError:
        payload = body.get_payload(decode=True)
        content = payload.decode("utf-8", "replace") if isinstance(payload, bytes) else ""
    return html_to_text(content) if body.get_content_type() == "text/html" else content


def html_to_text(source: str) -> str:
    source = re.sub(r"(?is)<(script|style|head)\b.*?</\1>", " ", source)
    # Mail apps wrap the quoted email in one of these.
    source = re.sub(r"""(?is)<(blockquote|div)\b[^>]*(class=["\']?gmail_quote|type=["\']?cite).*""", " ", source)
    source = re.sub(r"(?i)<br\s*/?>|</(p|div|li|tr|h\d)>", "\n", source)
    return html.unescape(re.sub(r"(?s)<[^>]+>", "", source))


_QUOTE_STARTS = re.compile(
    r"""(?imx)
    ^\s*>                                             # quoted lines
    | ^\s*on\b.{4,200}?\bwrote:\s*$                   # Gmail and Apple Mail
    | ^\s*-{2,}\s*original\ message\s*-{2,}           # Outlook
    | ^\s*-{5,}\s*forwarded\ message                  # forwards
    | ^\s*_{10,}\s*$                                  # Outlook on the web
    | ^\s*from:\s.+\n\s*(sent|date|to):\s             # header block
    """
)
_SIGNATURE = re.compile(r"(?im)^--\s*$|^\s*sent from my \w+.*$|^\s*get outlook for \w+.*$")


def strip_quoted(text: str) -> str:
    """Keep what the person typed. Everything from the first quoted line down is our own email."""
    text = text.replace("\r\n", "\n").replace("\u200b", "")
    # Gmail wraps a long "On ... wrote:" line in two.
    text = re.sub(r"(?im)^(\s*on\b[^\n]{4,200})\n([^\n]{0,200}\bwrote:\s*)$", r"\1 \2", text)
    quote = _QUOTE_STARTS.search(text)
    if quote and text[: quote.start()].strip():
        text = text[: quote.start()]
    elif quote:
        # Answers written below the quote.
        text = "\n".join(
            line
            for line in text.split("\n")
            if not line.lstrip().startswith(">") and not line.rstrip().endswith("wrote:")
        )
    signature = _SIGNATURE.search(text)
    if signature and text[: signature.start()].strip():
        text = text[: signature.start()]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(line.rstrip() for line in text.split("\n"))).strip()
