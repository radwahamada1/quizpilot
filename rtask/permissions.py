"""Default-deny permission gate. Enforced in code, independent of the model."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

import yaml


class Halt(Exception):
    """Stops the run. Never caught and retried by the agent loop."""


class PermissionDenied(Halt):
    pass


LOOPBACK = {"127.0.0.1", "localhost", "::1"}

# Checked against all visible text on the page.
TEXT_SIGNALS = [
    r"\bproctor(ed|ing|io|u)?\b",
    r"\block ?down browser\b",
    r"\brespondus\b|\bexamsoft\b|\bhonorlock\b|\bsafe exam browser\b",
    r"\bhono(u)?r (code|pledge)\b",
    r"\bacademic (integrity|honesty|misconduct)\b",
    r"\b(no|without)( the)?( use| help| aid| assistance)?( of)? (ai|a\.i\.|artificial intelligence|chatgpt|generative ai)\b",
    r"\b(ai|artificial intelligence|chatgpt|generative ai)\b[^.\n]{0,60}\b(not (permitted|allowed)|prohibited|forbidden|banned)\b",
    r"\b(do not|don't|must not|may not|cannot) use\b[^.\n]{0,40}\b(ai|chatgpt|artificial intelligence|outside (help|resources))\b",
    r"\bthis (is a|quiz is|test is|assessment is) graded\b",
    r"\b(timed|graded|secure|supervised) (exam|examination|assessment|quiz|test|assignment)\b",
    r"\bcounts? (toward|towards|for)\b[^.\n]{0,40}\b(grade|final score|certificate|certification|selection|hiring)\b",
    r"\bverify (that )?you are (a )?human\b|\bi'?m not a robot\b",
    # Arabic
    r"(ممنوع|يمنع|يُمنع|لا يسمح|لا يُسمح|غير مسموح|يحظر|يُحظر|محظور)[^.\n]{0,50}(الذكاء الاصطناعي|ذكاء اصطناعي|شات ?جي ?بي ?تي|المساعدة الخارجية|مساعدة خارجية)",
    r"(الذكاء الاصطناعي|ذكاء اصطناعي)[^.\n]{0,50}(ممنوع|غير مسموح|محظور|لا يسمح|لا يُسمح)",
    r"(بدون|دون) (استخدام|مساعدة|الاستعانة ب)[^.\n]{0,10}(الذكاء الاصطناعي|ذكاء اصطناعي)",
    r"(اختبار|امتحان) (مراقب|مُراقَب|مقيم|مُقيَّم|نهائي|رسمي|موقوت)",
    r"(النزاهة|الأمانة) (الأكاديمية|العلمية)|ميثاق الشرف",
    r"(يحتسب|يُحتسب|تحتسب|تُحتسب|يدخل|تدخل)[^.\n]{0,20}(الدرجة|الدرجات|التقييم|المعدل|الشهادة|القبول|الاختيار|التوظيف)",
    r"لست روبوت|تحقق من أنك (إنسان|انسان)",
]
# Checked only against title, headings and URL, since questions may mention exams.
HEADING_SIGNALS = [
    r"\b(final|mid-?term|entrance|certification|licensing|placement) (exam|examination|test|assessment)\b",
    r"\bexam(ination)?\b",
    r"امتحان|اختبار (نهائي|منتصف الفصل|القبول|قبول|تحديد المستوى)|الاختبار النهائي",
]

FORBIDDEN_LABEL = re.compile(
    r"^\W*(buy|pay|purchase|place order|check ?out|subscribe|donate|delete|remove account|"
    r"sign out|log ?out|accept (all|cookies|terms)|i agree|agree|clear (form|all( answers)?)|reset( form)?|start over)\b", re.I)
FINAL_LABEL = re.compile(
    r"^\W*(submit|finish|hand in|turn in|end (quiz|test|attempt|assignment)|"
    r"complete (quiz|test|attempt|assignment))\b", re.I)
PER_QUESTION_SUBMIT = re.compile(r"^\W*submit (my |this |your )?(answer|response)\W*$", re.I)


def origin_of(url: str) -> str:
    p = urlsplit(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        return ""
    host = f"[{p.hostname}]" if ":" in p.hostname else p.hostname
    port = p.port
    default = {"http": 80, "https": 443}[p.scheme]
    return f"{p.scheme}://{host}" + (f":{port}" if port and port != default else "")


@dataclass(frozen=True)
class Site:
    origin: str
    basis: str
    path_prefixes: tuple[str, ...] = ()
    allow_final_submit: bool = False


@dataclass
class Policy:
    sites: list[Site] = field(default_factory=list)

    @classmethod
    def load(cls, path: str | Path) -> "Policy":
        raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
        sites = []
        for i, s in enumerate(raw.get("sites") or []):
            origin = origin_of(str(s.get("origin", "")))
            if not origin or "*" in origin:
                raise ValueError(f"sites[{i}]: origin must be an exact http(s) origin")
            if origin.startswith("http://") and urlsplit(origin).hostname not in LOOPBACK:
                raise ValueError(f"sites[{i}]: {origin} must use https")
            if s.get("ai_permitted") is not True:
                continue
            basis = str(s.get("basis") or "").strip()
            if not basis:
                raise ValueError(f"sites[{i}]: say in 'basis' why AI help is permitted on {origin}")
            sites.append(Site(origin, basis, tuple(s.get("path_prefixes") or ()),
                              s.get("allow_final_submit") is True))
        return cls(sites)

    def site_for(self, url: str) -> Site | None:
        origin, path = origin_of(url), urlsplit(url).path or "/"
        for s in self.sites:
            if s.origin == origin and (not s.path_prefixes or any(
                    path == p.rstrip("/") or path.startswith(p.rstrip("/") + "/")
                    for p in s.path_prefixes)):
                return s
        return None

    def require_url(self, url: str) -> Site:
        site = self.site_for(url)
        if site is None:
            raise PermissionDenied(f"{origin_of(url) or url} is not a permitted site in sites.yaml")
        return site

    def require_page(self, url: str, title: str, headings: str, text: str) -> Site:
        site = self.require_url(url)
        found = find_restriction(url, title, headings, text)
        if found:
            raise PermissionDenied(f'page shows an assessment restriction: "{found}"')
        return site


def find_restriction(url: str, title: str, headings: str, text: str) -> str | None:
    everything = "\n".join((title, headings, text))
    for pat in TEXT_SIGNALS:
        if m := re.search(pat, everything, re.I):
            return m.group(0)
    path_words = re.sub(r"[/_\-.]+", " ", urlsplit(url).path)
    for pat in HEADING_SIGNALS:
        if m := re.search(pat, "\n".join((title, headings, path_words)), re.I):
            return m.group(0)
    return None


def require_control(site: Site, label: str, role: str, flagged_final: bool) -> None:
    """Refuse purchase/delete/consent controls, and final submission unless enabled."""
    if role in ("radio", "checkbox", "option", "select", "text"):
        return
    if FORBIDDEN_LABEL.search(label):
        raise PermissionDenied(f'the agent never presses "{label}"')
    final = flagged_final or (FINAL_LABEL.search(label) and not PER_QUESTION_SUBMIT.search(label))
    if final and not site.allow_final_submit:
        raise Halt(f'reached "{label}". Review the answers and submit yourself, '
                   "or set allow_final_submit: true for this site")
