"""Tailor a resume to one job posting.

General engine: works with any role profile folder that has a role.json
(keywords) and a resume.json (your real experience).

What it does:
  - finds which profile keywords the posting mentions
  - reorders bullets, projects, and skills so the best matches come first
  - picks the best-fitting variant when a bullet has alternate wordings
  - reports gaps: keywords the posting wants that your resume never shows

What it never does:
  - add a skill or claim that is not already in resume.json
  - submit anything anywhere

Usage:
    python3 -m jobassist.tailor --profile profiles/cloud-devops --posting samples/posting-example.json
    python3 -m jobassist.tailor --profile profiles/cloud-devops --posting job.txt --out packets/job.md
"""

import argparse
import json
import re
import sys
from pathlib import Path

TIER_WEIGHTS = {"must_have": 3, "nice_to_have": 2, "soft_skills": 1}
DEFAULT_WEIGHT = 1


class TailorError(Exception):
    """Raised for bad input the user can fix (missing file, empty posting)."""


# ---------- loading ----------

def load_json(path):
    path = Path(path)
    if not path.is_file():
        raise TailorError(f"File not found: {path}")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise TailorError(f"{path} is not valid JSON: {error}") from error


def load_posting(path):
    """Accept a normalized posting .json or a plain .txt of the job description."""
    path = Path(path)
    if path.suffix == ".json":
        posting = load_json(path)
    elif path.is_file():
        posting = {"title": path.stem, "company": "", "url": "",
                   "description": path.read_text(encoding="utf-8")}
    else:
        raise TailorError(f"File not found: {path}")
    if not posting.get("description", "").strip():
        raise TailorError(f"Posting {path} has no description text.")
    return posting


# ---------- keyword matching ----------

def term_found(term, text):
    """Whole-term match so 'go' does not match 'google'."""
    return re.search(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", text) is not None


def build_vocabulary(role):
    """Map every term the profile cares about to its weight."""
    vocab = {term: DEFAULT_WEIGHT for term in role.get("candidate_terms", [])}
    for tier, weight in TIER_WEIGHTS.items():
        for term in role.get("keywords", {}).get(tier, []):
            vocab[term] = max(weight, vocab.get(term, 0))
    return vocab


def find_terms(text, vocab, aliases):
    """Return the set of vocabulary terms present in text (aliases count)."""
    text = text.lower()
    found = set()
    for term in vocab:
        spellings = [term] + aliases.get(term, [])
        if any(term_found(s.lower(), text) for s in spellings):
            found.add(term)
    return found


def score(text, wanted, vocab, aliases, extra_tags=()):
    hits = find_terms(text, vocab, aliases) | (set(extra_tags) & set(vocab))
    matched = hits & wanted
    return sum(vocab[t] for t in matched), matched


# ---------- tailoring ----------

def best_variant(bullet, wanted, vocab, aliases):
    """A bullet is a string, or {"variants": [...], "tags": [...]}."""
    if isinstance(bullet, str):
        variants, tags = [bullet], []
    else:
        variants, tags = bullet.get("variants", []), bullet.get("tags", [])
    if not variants:
        return 0, set(), ""
    scored = [(*score(v, wanted, vocab, aliases, tags), v) for v in variants]
    # highest score wins; ties keep the first (your default wording)
    return max(scored, key=lambda item: item[0])


def rank_bullets(bullets, wanted, vocab, aliases):
    picked = [best_variant(b, wanted, vocab, aliases) for b in bullets]
    order = sorted(range(len(picked)), key=lambda i: -picked[i][0])  # stable
    return [picked[i] for i in order]


def tailor(resume, role, posting):
    vocab = build_vocabulary(role)
    aliases = role.get("aliases", {})
    posting_text = " ".join([posting.get("title", ""), posting.get("description", "")])
    wanted = find_terms(posting_text, vocab, aliases)

    shown = set()

    def track(ranked):
        for _, matched, _ in ranked:
            shown.update(matched)
        return [text for _, _, text in ranked]

    experience = []
    for job in resume.get("experience", []):
        ranked = rank_bullets(job.get("bullets", []), wanted, vocab, aliases)
        experience.append({**job, "bullets": track(ranked)})

    projects = []
    for project in resume.get("projects", []):
        ranked = rank_bullets(project.get("bullets", []), wanted, vocab, aliases)
        total = sum(s for s, _, _ in ranked)
        projects.append((total, {**project, "bullets": track(ranked)}))
    projects = [p for _, p in sorted(projects, key=lambda item: -item[0])]

    skills = {}
    for group, items in resume.get("skills", {}).items():
        hits = [i for i in items if find_terms(i, vocab, aliases) & wanted]
        for item in hits:
            shown.update(find_terms(item, vocab, aliases) & wanted)
        skills[group] = hits + [i for i in items if i not in hits]

    must = set(role.get("keywords", {}).get("must_have", []))
    return {
        "posting": posting,
        "wanted": sorted(wanted, key=lambda t: (-vocab[t], t)),
        "matched": sorted(shown, key=lambda t: (-vocab[t], t)),
        "gaps": sorted(wanted - shown, key=lambda t: (-vocab[t], t)),
        "must_have_coverage": (len(must & wanted & shown), len(must & wanted)),
        "resume": {**resume, "experience": experience, "projects": projects, "skills": skills},
    }


# ---------- output ----------

def render_markdown(result):
    posting, resume = result["posting"], result["resume"]
    got, of = result["must_have_coverage"]
    heading = posting.get("title", "")
    if posting.get("company"):
        heading += f" at {posting['company']}"
    lines = [
        f"# Tailored resume: {heading}",
        "",
        f"Posting: {posting.get('url') or 'n/a'}",
        "",
        "## Match report (for you, not the employer)",
        f"- Must-have keywords covered: {got} of {of}",
        f"- Posting keywords you show: {', '.join(result['matched']) or 'none'}",
        f"- Gaps (posting wants, resume does not show): {', '.join(result['gaps']) or 'none'}",
        "- Gaps are NOT added to the resume. Only list a skill you can defend in an interview.",
        "",
        "---",
        "",
        f"# {resume.get('name', '')}",
        resume.get("headline", ""),
        "",
    ]
    if resume.get("summary"):
        lines += ["## Summary", resume["summary"], ""]
    lines.append("## Skills")
    for group, items in resume["skills"].items():
        lines.append(f"- **{group}:** {', '.join(items)}")
    lines += ["", "## Experience"]
    for job in resume["experience"]:
        lines.append(f"### {job.get('title', '')}, {job.get('company', '')} ({job.get('dates', '')})")
        lines += [f"- {b}" for b in job["bullets"]] + [""]
    if resume["projects"]:
        lines.append("## Projects")
        for project in resume["projects"]:
            lines.append(f"### {project.get('name', '')}")
            lines += [f"- {b}" for b in project["bullets"]] + [""]
    certs = resume.get("certifications", {})
    if certs:
        lines.append("## Certifications")
        lines += [f"- {c}" for c in certs.get("earned", [])]
        lines += [f"- {c} (in progress)" for c in certs.get("in_progress", [])]
        lines.append("")
    if resume.get("education"):
        lines.append("## Education")
        lines += [f"- {e}" for e in resume["education"]]
    return "\n".join(lines).rstrip() + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description="Tailor a resume to one posting (no submitting).")
    parser.add_argument("--profile", required=True, help="folder with role.json and resume.json")
    parser.add_argument("--posting", required=True, help="posting .json (normalized) or .txt")
    parser.add_argument("--out", help="write markdown here instead of printing it")
    args = parser.parse_args(argv)

    try:
        profile = Path(args.profile)
        role = load_json(profile / "role.json")
        resume = load_json(profile / "resume.json")
        posting = load_posting(args.posting)
    except TailorError as error:
        sys.exit(f"error: {error}")

    output = render_markdown(tailor(resume, role, posting))
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(output, encoding="utf-8")
        print(f"Saved tailored resume to {args.out}")
    else:
        print(output)


if __name__ == "__main__":
    main()
