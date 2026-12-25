"""Helpers for handling untrusted text and secrets."""
import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

SECRET = re.compile(r"(sk-[A-Za-z0-9_\-]{8,}|tvly-[A-Za-z0-9_\-]{8,}|Bearer\s+\S+)")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")


def redact(text: str) -> str:
    return EMAIL.sub("[email]", SECRET.sub("[secret]", text))


def as_data(tag: str, text: str) -> str:
    """Wrap untrusted text so the model can tell it apart from instructions.
    Angle brackets are neutralised so a page cannot close the tag early.
    This lowers injection risk; it does not remove it."""
    safe = text.replace("<", "&lt;").replace(">", "&gt;")
    return f"<{tag}>\n{safe}\n</{tag}>"


def strip_links(text: str) -> str:
    """Model-written prose may not carry links: only stored sources are cited."""
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    return re.sub(r"(https?://|www\.)\S+", "[link removed]", text).strip()


def one_line(text: str) -> str:
    return re.sub(r"[\[\]<>`]", "", " ".join(text.split()))


def is_web_url(url: str) -> bool:
    parts = urlsplit(url)
    return parts.scheme in ("http", "https") and bool(parts.hostname) and not parts.username


def canonical_url(url: str) -> str:
    """Same page, same key: used for deduplication."""
    p = urlsplit(url.strip())
    query = urlencode([(k, v) for k, v in parse_qsl(p.query) if not k.lower().startswith(("utm_", "fbclid", "gclid"))])
    host = p.netloc.lower().removeprefix("www.")
    return urlunsplit(("https", host, p.path.rstrip("/"), query, ""))


def in_domains(url: str, domains: list[str]) -> bool:
    if not domains:
        return True
    host = (urlsplit(url).hostname or "").lower()
    return any(host == d or host.endswith("." + d) for d in (x.split("/")[0] for x in domains))
