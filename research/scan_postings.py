"""Ticket 0 research helper.

Reads a role profile, pulls matching postings from public Greenhouse and
Lever job board APIs, and counts how often each candidate term appears.
Read-only: it never submits anything anywhere.

Usage:
    python research/scan_postings.py profiles/cloud-devops/role.json
"""

import html
import json
import re
import sys
import urllib.error
import urllib.request
from collections import Counter

GREENHOUSE_URL = "https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true"
LEVER_URL = "https://api.lever.co/v0/postings/{slug}?mode=json"
TIMEOUT_SECONDS = 45


def fetch_json(url):
    """Return parsed JSON, or None if the source is down or bad."""
    request = urllib.request.Request(url, headers={"User-Agent": "job-assistant-research"})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            return json.load(response)
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as error:
        print(f"  skipped {url}: {error}", file=sys.stderr)
        return None


def strip_html(text):
    """Greenhouse content is escaped HTML; turn it into plain lowercase text."""
    text = html.unescape(text or "")
    text = re.sub(r"<[^>]+>", " ", text)
    return text.lower()


def greenhouse_postings(slug):
    data = fetch_json(GREENHOUSE_URL.format(slug=slug)) or {}
    for job in data.get("jobs", []):
        yield f"greenhouse/{slug}", job.get("title", ""), strip_html(job.get("content"))


def lever_postings(slug):
    data = fetch_json(LEVER_URL.format(slug=slug)) or []
    for job in data:
        parts = [job.get("descriptionPlain", ""), job.get("additionalPlain", "")]
        for section in job.get("lists", []):
            parts.append(strip_html(section.get("content")))
        yield f"lever/{slug}", job.get("text", ""), " ".join(parts).lower()


def title_matches(title, patterns):
    title = title.lower()
    return any(re.search(rf"\b{re.escape(p)}\b", title) for p in patterns)


def term_found(term, text):
    return re.search(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", text) is not None


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    with open(sys.argv[1], encoding="utf-8") as f:
        profile = json.load(f)

    postings = []
    for slug in profile["sources"].get("greenhouse", []):
        postings.extend(greenhouse_postings(slug))
    for slug in profile["sources"].get("lever", []):
        postings.extend(lever_postings(slug))

    matched = [p for p in postings if title_matches(p[1], profile["title_patterns"])]
    if not matched:
        sys.exit("No matching postings found. Add sources or widen title_patterns.")

    counts = Counter()
    for _, _, text in matched:
        for term in profile["candidate_terms"]:
            if term_found(term, text):
                counts[term] += 1

    print(f"\nScanned {len(postings)} postings, {len(matched)} matched the role.\n")
    print("Matched postings:")
    for source, title, _ in matched:
        print(f"  [{source}] {title}")
    print(f"\n{'term':<24}{'postings':>9}{'share':>8}")
    for term, n in counts.most_common():
        print(f"{term:<24}{n:>9}{n / len(matched):>8.0%}")


if __name__ == "__main__":
    main()
