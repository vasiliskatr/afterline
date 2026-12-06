#!/usr/bin/env python3
"""Local JSON/JSONL store. Python 3.9+, macOS/Linux; no dependencies/network.

The JSONL log is authoritative. The JSON profile is its atomic, rebuildable view.
Every process locks the evidence file itself, so there is no third data store.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from datetime import datetime, timedelta, timezone
import fcntl

SCHEMA = 2
SOURCES = {"independently_typed", "user_attested_independent"}
KNOWN_ASSISTED = {"selected_or_edited_suggestion", "programmatic_fill", "rewritten_edit",
                  "rewritten_submission", "completion_acceptance", "non_composer", "synthetic"}
DEFAULT_SETTINGS = {"paused": False, "guide": True, "model": "haiku",
    "guide_limit": 5, "suggestion_count": 3, "retrieval_limit": 8,
    "retention_days": 90, "consolidate_every": 0}
# Inclusive ranges. suggestion_count stops at 9: the hotkeys are single digits.
INT_SETTINGS = {"guide_limit": (0, 10), "suggestion_count": (1, 9), "retrieval_limit": (1, 20),
    "retention_days": (7, 3650), "consolidate_every": (0, 100)}
# Folders a sync client uploads. The store must stay on this machine only.
SYNCED_MARKERS = ("/Library/Mobile Documents/", "/Library/CloudStorage/", "/Dropbox/",
                  "/OneDrive/", "/Google Drive/", "/iCloud Drive/", "/Box/")
# Statuses a consolidation may group. Mixed and retired preferences are not generalised.
GROUPABLE = {"candidate", "active"}
AUTO_COMPACT_INTERVAL = timedelta(days=1)
DEFAULT_DIR = "~/.claude/afterline"
PROFILE = "profile.json"
# Names from before the mod was renamed from User Essence.
LEGACY_DIR = "~/.claude/user-essence"
LEGACY_PROFILE = "user_essence.json"


def fingerprint(text):
    return hashlib.sha256(text.strip().encode()).hexdigest()


def known_assisted(item):
    return bool(item.get("assisted") or item.get("selection") or item.get("exclusion") in KNOWN_ASSISTED)


def stamp():
    return datetime.now(timezone.utc).isoformat()


def parse_time(value):
    return datetime.fromisoformat(value)


def bounded_string(value, maximum):
    return isinstance(value, str) and 0 < len(value.strip()) <= maximum


def check_local(root):
    resolved = str(root.resolve()) + "/"
    if os.environ.get("AFTERLINE_ALLOW_SYNCED") != "1" and any(m in resolved for m in SYNCED_MARKERS):
        raise ValueError(f"Refusing a store inside a cloud-synced folder ({root}). "
                         "Choose a local AFTERLINE_DIR, or set AFTERLINE_ALLOW_SYNCED=1.")


def status_of(pattern, sessions, consolidated):
    """Derive a pattern's status from its dated support/contradiction history."""
    if consolidated:
        # A generalised pattern needs more than two one-off candidates from one sitting.
        supported = len(pattern["support"]) >= 3 or len(sessions) >= 2
    else:
        supported = len(pattern["support"]) >= 2 or bool(pattern["explicit_evidence"])
    if pattern["contradictions"]:
        recent = [relation for _, _, relation in sorted(pattern["history"])[-2:]]
        if recent == ["contradict", "contradict"]:
            return "retired"
        if recent != ["support", "support"]:
            return "mixed"
    return "active" if supported else "candidate"


def project_log(events):
    evidence, interpretations, blocked, processed = {}, {}, set(), set()
    consolidations, settings, last_compaction = [], dict(DEFAULT_SETTINGS), None
    reviewed, changed = {}, {}
    for event in events:
        kind = event.get("type")
        if kind == "interaction":
            evidence[event["id"]] = event
        elif kind == "interpretation":
            interpretations[event["evidence_id"]] = event
        elif kind == "forget":
            blocked.add(event["pattern_id"])
        elif kind == "settings":
            # Old logs can contain settings that this version no longer uses.
            settings.update({k: v for k, v in event["values"].items() if k in DEFAULT_SETTINGS})
        elif kind == "consolidation":
            consolidations.append(event)
        elif kind == "consolidation_review":
            project, through = event["project"], event["through"]
            reviewed[project] = max(reviewed.get(project, ""), through)
        elif kind == "compaction":
            last_compaction = event["at"]
    patterns = {}
    # Generalised patterns exist before the evidence is read, so evidence that
    # supports or contradicts them directly attaches to them. Forgetting one undoes it.
    for c in consolidations:
        if c["parent_id"] in blocked or c["parent_id"] in patterns:
            continue
        patterns[c["parent_id"]] = {"id": c["parent_id"], "trigger": c["trigger"],
            "preference": c["preference"], "scope": c["scope"], "project": c["project"],
            "tags": c["tags"], "support": [], "contradictions": [], "explicit_evidence": [],
            "history": [], "children": [],
            "consolidated_at": c["at"]}
    for order, (eid, item) in enumerate(interpretations.items()):
        ev = evidence.get(eid)
        if not ev or ev.get("source") not in SOURCES or ev.get("eligible") is not True:
            continue
        processed.add(eid)
        for obs in item["observations"]:
            pid = obs["pattern_id"]
            if pid in blocked:
                continue
            if pid not in patterns:
                # A contradiction alone cannot create a preference.
                if obs["relation"] != "support":
                    continue
                patterns[pid] = {"id": pid, "trigger": obs["trigger"],
                    "preference": obs["preference"], "scope": obs["scope"],
                    "project": ev["project"] if obs["scope"] == "project" else None,
                    "tags": obs["tags"], "support": [], "contradictions": [],
                    "explicit_evidence": [], "history": []}
            pattern = patterns[pid]
            target = pattern["support" if obs["relation"] == "support" else "contradictions"]
            if eid not in target:
                target.append(eid)
                pattern["history"].append((ev["at"], order, obs["relation"]))
            if obs["explicit"] and obs["relation"] == "support" and eid not in pattern["explicit_evidence"]:
                pattern["explicit_evidence"].append(eid)
            changed[pid] = max(changed.get(pid, ""), item["at"])
    # Roll each group's children into it, in the order the groups were made, so
    # a group of groups sees its children's totals.
    for c in consolidations:
        parent = patterns.get(c["parent_id"])
        if not parent or parent.get("children"):
            continue
        for cid in c["child_ids"]:
            child = patterns.get(cid)
            if not child or child.get("parent") or cid == parent["id"]:
                continue
            child["parent"] = parent["id"]
            parent["children"].append(cid)
            for key in ("support", "contradictions", "explicit_evidence"):
                parent[key] += [e for e in child[key] if e not in parent[key]]
            parent["history"] += [h for h in child["history"] if h not in parent["history"]]
            pid = parent["id"]
            changed[pid] = max(changed.get(pid, ""), changed.get(cid, ""))
        if not parent["children"] and not parent["support"]:
            del patterns[parent["id"]]
    unreviewed = {"global": 0, "projects": {}}
    for pattern in patterns.values():
        dates = [at for at, _, _ in pattern["history"]]
        pattern["first_seen"], pattern["last_seen"] = min(dates), max(dates)
        if pattern.get("parent"):
            pattern["status"] = "merged"
        else:
            sessions = {evidence[e]["session"] for e in pattern["support"] if e in evidence}
            pattern["status"] = status_of(pattern, sessions, "consolidated_at" in pattern)
            project = pattern["project"]
            if pattern["status"] in GROUPABLE and changed[pattern["id"]] > reviewed.get(project, ""):
                if project is None:
                    unreviewed["global"] += 1
                else:
                    counts = unreviewed["projects"]
                    counts[project] = counts.get(project, 0) + 1
        pattern["support_count"] = len(pattern["support"])
        del pattern["history"]
    return {"schema_version": SCHEMA, "updated_at": events[-1]["at"] if events else None,
        "settings": settings, "patterns": list(patterns.values()), "forgotten_pattern_ids": sorted(blocked),
        "stats": {"eligible_interactions": sum(e.get("eligible") is True for e in evidence.values()),
            "excluded_interactions": sum(e.get("eligible") is not True for e in evidence.values()),
            "processed_interactions": len(processed),
            "unreviewed_patterns": unreviewed,
            "last_compaction": last_compaction},
        "pending": [e for eid, e in evidence.items() if e.get("eligible") is True and eid not in processed]}


def clean_tags(tags):
    return [t.lower() for t in (tags if isinstance(tags, list) else []) if bounded_string(t, 40)][:8]


def normalize_observations(raw, evidence, profile):
    if not isinstance(raw, list):
        raise ValueError("observations must be an array")
    existing = {p["id"]: p for p in profile["patterns"]}
    normalized, seen = [], set()
    for obs in raw[:3]:
        if not isinstance(obs, dict) or obs.get("evidence_id") != evidence["id"]:
            continue
        if obs.get("relation") not in {"support", "contradict"}:
            continue
        pid = obs.get("pattern_id")
        if pid:
            # Preserve the original target so evidence stays with a child when
            # its group is undone. The profile rolls it up to the group.
            if pid not in existing:
                continue
            pattern = existing[pid]
            if pattern["scope"] == "project" and pattern["project"] != evidence["project"]:
                continue
            fields = {k: pattern[k] for k in ("trigger", "preference", "scope", "tags")}
        else:
            if obs["relation"] != "support" or obs.get("scope") not in {"project", "global"}:
                continue
            if not bounded_string(obs.get("trigger"), 300) or not bounded_string(obs.get("preference"), 600):
                continue
            if obs["scope"] == "global" and obs.get("explicit") is not True:
                continue
            fields = {k: obs[k].strip() for k in ("trigger", "preference", "scope")}
            fields["tags"] = clean_tags(obs.get("tags"))
            scope_key = evidence["project"] if fields["scope"] == "project" else "global"
            pid = "p_" + fingerprint(scope_key + "|" + fields["trigger"].lower() + "|" + fields["preference"].lower())[:16]
        if pid in seen or pid in profile["forgotten_pattern_ids"]:
            continue
        seen.add(pid)
        normalized.append({**fields, "pattern_id": pid, "relation": obs["relation"],
            "explicit": obs.get("explicit") is True})
    return normalized


def normalize_groups(raw, profile):
    """Validate a model's proposed groups. Each needs two or more existing,
    ungrouped patterns of one scope and project, and a bounded general statement."""
    if not isinstance(raw, list):
        raise ValueError("groups must be an array")
    existing = {p["id"]: p for p in profile["patterns"]}
    groups, used = [], set()
    for group in raw[:10]:
        if not isinstance(group, dict) or not isinstance(group.get("child_ids"), list):
            continue
        ids = list(dict.fromkeys(i for i in group["child_ids"] if isinstance(i, str)))
        children = [existing.get(i) for i in ids]
        if len(ids) < 2 or any(c is None or c["status"] not in GROUPABLE for c in children):
            continue
        if used & set(ids) or len({(c["scope"], c["project"]) for c in children}) != 1:
            continue
        if not bounded_string(group.get("trigger"), 300) or not bounded_string(group.get("preference"), 600):
            continue
        scope, project = children[0]["scope"], children[0]["project"]
        trigger, preference = group["trigger"].strip(), group["preference"].strip()
        pid = "g_" + fingerprint((project or "global") + "|" + trigger.lower() + "|" + preference.lower())[:16]
        if pid in existing or pid in profile["forgotten_pattern_ids"]:
            continue
        used |= set(ids)
        tags = clean_tags(group.get("tags")) or sorted({t for c in children for t in c["tags"]})[:8]
        groups.append({"parent_id": pid, "trigger": trigger, "preference": preference, "scope": scope,
            "project": project, "tags": tags, "child_ids": ids})
    return groups


def dispatch(action, data, events, profile):
    if profile["settings"]["paused"] and action in {"append", "learn", "consolidate"}:
        return [], {"paused": True}
    evidence = {e["id"]: e for e in events if e["type"] == "interaction"}
    if action == "load":
        return [], {}
    if action == "append":
        item = dict(data)
        if item.get("type") not in {"interaction", "suggestions", "selection"}:
            raise ValueError("Invalid event type")
        if not bounded_string(item.get("id"), 300):
            raise ValueError("Missing event id")
        if any(e.get("id") == item["id"] for e in events):
            return [], {"duplicate": True}
        if item["type"] == "interaction":
            if not all(bounded_string(item.get(k), n) for k, n in (("session", 300), ("project", 4096), ("text", 16000))):
                raise ValueError("Invalid interaction")
            if item.get("eligible") is True and item.get("source") not in SOURCES:
                raise ValueError("Unverified interaction cannot be evidence")
            item["eligible"] = item.get("eligible") is True and item.get("source") in SOURCES
            item["text_hash"] = fingerprint(item["text"])
            # A reviewed history import cannot launder a known assisted response.
            same = [e for e in evidence.values() if e["session"] == item["session"] and
                (e.get("message_uuid") and e.get("message_uuid") == item.get("message_uuid") or
                 e["text_hash"] == item["text_hash"])]
            if item["source"] == "user_attested_independent":
                if any(known_assisted(e) for e in same):
                    return [], {"rejected": "This message was recorded as assisted; it cannot be imported."}
                if any(e.get("eligible") is True for e in same):
                    return [], {"duplicate": True}
        item["at"] = stamp()
        return [item], {}
    if action == "learn":
        eid = data.get("evidence_id")
        ev = evidence.get(eid)
        if not ev or not ev.get("eligible") or ev.get("source") not in SOURCES:
            raise ValueError("Learning requires independently typed evidence")
        if any(e["type"] == "interpretation" and e["evidence_id"] == eid for e in events):
            return [], {"duplicate": True}
        observations = normalize_observations(data.get("observations"), ev, profile)
        return [{"type": "interpretation", "evidence_id": eid, "observations": observations, "at": stamp()}], {}
    if action == "consolidate":
        groups = normalize_groups(data.get("groups"), profile)
        at = stamp()
        reviews = []
        if "through" in data:
            # New evidence that arrives during the request stays unreviewed.
            project, through = data["project"], data["through"]
            if parse_time(through) > parse_time(profile["updated_at"]):
                raise ValueError("Grouping review references a future snapshot")
            groups = [g for g in groups if g["project"] == project]
            reviews.append({"type": "consolidation_review", "project": project, "through": through, "at": at})
        return [{"type": "consolidation", **g, "at": at} for g in groups] + reviews, {"consolidated": len(groups)}
    if action == "settings":
        values = {}
        for k, v in data.items():
            if k in {"paused", "guide"} and isinstance(v, bool):
                values[k] = v
            elif k == "model" and bounded_string(v, 150) and re.fullmatch(r"[a-zA-Z0-9._:/-]+", v):
                values[k] = v
            elif k in INT_SETTINGS and type(v) is int and INT_SETTINGS[k][0] <= v <= INT_SETTINGS[k][1]:
                values[k] = v
            elif k in INT_SETTINGS:
                raise ValueError(f"{k} must be a whole number from {INT_SETTINGS[k][0]} to {INT_SETTINGS[k][1]}")
            else:
                raise ValueError(f"Unknown setting {k}")
        return [{"type": "settings", "values": values, "at": stamp()}], {}
    if action == "forget":
        pid = data.get("pattern_id")
        if pid not in {p["id"] for p in profile["patterns"]}:
            raise ValueError("Unknown pattern id")
        return [{"type": "forget", "pattern_id": pid, "at": stamp()}], {}
    raise ValueError("Unknown action")


def compact(events, profile, now):
    """Rewrite the log to what the profile still needs.

    - Pending eligible replies stay whole: nothing has been learned from them yet.
    - Other replies lose their text. Known assisted replies keep enough identity
      to block future history imports, even beyond the retention window.
    - Old uncited replies and their interpretations are otherwise dropped, as
      are old suggestion and selection records.
    - Settings collapse into one record. Forgets and groups are kept.
    The projected preferences are unchanged.
    """
    cutoff = now - timedelta(days=profile["settings"]["retention_days"])
    cited = {e for p in profile["patterns"] for k in ("support", "contradictions") for e in p[k]}
    processed = {e["evidence_id"] for e in events if e["type"] == "interpretation"}
    dropped, kept, stripped, latest_review = set(), [], 0, {}
    for event in events:
        kind, old = event.get("type"), parse_time(event["at"]) < cutoff
        if kind == "interaction":
            if event.get("eligible") is True and event["id"] not in processed:
                kept.append(event)
            elif old and event.get("eligible") is not True and known_assisted(event):
                slim = {k: event[k] for k in ("type", "id", "at", "session", "text_hash", "message_uuid") if k in event}
                stripped += "text" in event
                kept.append({**slim, "eligible": False, "assisted": True, "compacted": True})
            elif old and event["id"] not in cited:
                dropped.add(event["id"])
            else:
                slim = {k: v for k, v in event.items() if k not in ("text", "previous_assistant")}
                stripped += len(slim) != len(event)
                kept.append({**slim, "compacted": True})
        elif kind == "interpretation":
            if event["evidence_id"] not in dropped:
                kept.append(event)
        elif kind in ("suggestions", "selection"):
            if old:
                dropped.add(event["id"])
            else:
                kept.append(event)
        elif kind == "consolidation_review":
            project = event["project"]
            if project not in latest_review or latest_review[project]["through"] < event["through"]:
                latest_review[project] = event
        elif kind not in ("settings", "compaction"):
            kept.append(event)
    changed = {k: v for k, v in profile["settings"].items() if DEFAULT_SETTINGS.get(k) != v}
    head = [{"type": "settings", "values": changed, "at": events[0]["at"]}] if changed and events else []
    record = {"type": "compaction", "at": now.isoformat(), "dropped": len(dropped), "stripped": stripped}
    return head + kept + list(latest_review.values()) + [record], record


def write_lines(stream, events):
    for event in events:
        stream.write(json.dumps(event, ensure_ascii=False, separators=(",", ":")) + "\n")


def staging(root):
    return root / "evidence.jsonl.compacting", root / "evidence.jsonl.compacting.tmp"


def recover_compaction(root, log):
    """Finish or discard a compaction a crash interrupted. The staged copy is
    complete once renamed into place, so it replaces a possibly torn log."""
    staged, partial = staging(root)
    if partial.exists():
        partial.unlink()
    if staged.exists():
        log.seek(0)
        log.truncate()
        log.write(staged.read_text(encoding="utf-8"))
        log.flush()
        os.fsync(log.fileno())
        staged.unlink()


def rewrite(root, log, events):
    staged, partial = staging(root)
    fd = os.open(partial, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as stream:
        write_lines(stream, events)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(partial, staged)
    # Rewrite in place: other sessions wait on this file's lock, not on its name.
    log.seek(0)
    log.truncate()
    write_lines(log, events)
    log.flush()
    os.fsync(log.fileno())
    staged.unlink()


def file_report(root):
    report = []
    for name in ("evidence.jsonl", PROFILE):
        path = root / name
        if path.exists():
            info = path.stat()
            report.append({"path": str(path), "mode": oct(info.st_mode & 0o777), "bytes": info.st_size})
    return report


def migrate_default_dir():
    """Move the pre-rename store to the default location once, keeping its evidence."""
    new, old = Path(DEFAULT_DIR).expanduser(), Path(LEGACY_DIR).expanduser()
    if new.exists() or old.is_symlink() or not old.is_dir():
        return
    try:
        os.rename(old, new)
    except OSError:
        pass  # Another session moved it first, or the move is not possible; start fresh.


def run(root, action, data):
    root = Path(root).expanduser()
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    check_local(root)
    os.chmod(root, 0o700)
    log_path = root / "evidence.jsonl"
    profile_path = root / PROFILE
    # The profile is a rebuildable view of the log; drop the pre-rename copy.
    legacy = root / LEGACY_PROFILE
    if legacy.is_file() and not legacy.is_symlink():
        legacy.unlink()
    if log_path.is_symlink() or profile_path.is_symlink():
        raise ValueError("Refusing symlinked memory files")
    fd = os.open(log_path, os.O_RDWR | os.O_CREAT, 0o600)
    with os.fdopen(fd, "r+", encoding="utf-8") as log:
        fcntl.flock(log, fcntl.LOCK_EX)
        os.fchmod(log.fileno(), 0o600)
        recover_compaction(root, log)
        log.seek(0)
        contents = log.read()
        # A torn final record is an error, not silent erasure of existing evidence.
        if contents and not contents.endswith("\n"):
            raise ValueError("Incomplete final evidence record. Back up evidence.jsonl and repair its last line before continuing.")
        events = [json.loads(line) for line in contents.splitlines() if line.strip()]
        profile = project_log(events)
        added, result = [], {}
        if action == "wipe":
            # Erase all evidence and preferences; keep non-default settings so a
            # paused profile stays paused.
            kept = {k: v for k, v in profile["settings"].items() if DEFAULT_SETTINGS.get(k) != v}
            log.seek(0)
            log.truncate()
            events, result = [], {"wiped": True}
            added = [{"type": "settings", "values": kept, "at": stamp()}] if kept else []
        elif action == "compact":
            now = datetime.now(timezone.utc)
            last = profile["stats"]["last_compaction"]
            if not (data.get("auto") and last and now - parse_time(last) < AUTO_COMPACT_INTERVAL):
                events, record = compact(events, profile, now)
                rewrite(root, log, events)
                result = {"compacted": record}
        else:
            added, result = dispatch(action, data, events, profile)
        write_lines(log, added)
        log.flush()
        if added or action == "wipe":
            os.fsync(log.fileno())
        profile = project_log(events + added)
        pending = profile.pop("pending")
        temporary = None
        try:
            with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=root, delete=False) as stream:
                temporary = stream.name
                os.chmod(temporary, 0o600)
                json.dump(profile, stream, ensure_ascii=False, indent=2)
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, profile_path)
        finally:
            if temporary and os.path.exists(temporary):
                os.unlink(temporary)
        return {**result, "profile": profile, "pending": pending[:40],
            "pending_count": len(pending), "directory": str(root), "files": file_report(root)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["load", "append", "learn", "consolidate", "settings", "forget", "compact", "wipe"])
    parser.add_argument("--directory", default=os.environ.get("AFTERLINE_DIR"))
    args = parser.parse_args()
    if args.directory is None:
        migrate_default_dir()
        args.directory = DEFAULT_DIR
    try:
        data = json.load(sys.stdin)
        print(json.dumps(run(args.directory, args.action, data), ensure_ascii=False))
    except Exception as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
