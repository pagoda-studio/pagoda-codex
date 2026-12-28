"""Local Pagoda discovery. Use python3 -I -B, an explicit file list and a map on stdin.

No network, subprocess, project imports, directory walks, repository writes or
evaluation of customer code. Only preview output is for MCP.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import PurePath
import re
import stat
import sys
import tomllib
import unicodedata


ALIAS = re.compile(r"[a-z][a-z0-9-]{0,47}")
AUTHORITY = {"configuration", "policy", "export", "owner"}
STRUCTURE = {"code", "schema", "example", "inferred", "reply", "remote"}
SCOPE = ("platform", "bot", "environment", "channel")
GROUPS = ("entry_points", "tools", "integrations", "limits", "rules")
EFFECTS = {"information", "side_effect", "unsupported"}
PLACEHOLDERS = {"tbd", "unknown", "missing", "unresolved", "unverified", "pending"}
ENABLED = {"1", "1.0", "true", "yes", "on", "active", "enabled", "available"}
DISABLED = {"0", "0.0", "false", "no", "off", "inactive", "disabled", "unavailable",
            "not enabled", "not active", "not available", "unsupported", "deactivated"}
SWITCHES = {"enabled", "active", "available", "status", "state"}
NEGATED = {"disabled", "inactive", "unavailable", "blocked", "deactivated",
           "notenabled", "notactive", "notavailable"}
ACTIVATION_FIELDS = SWITCHES | NEGATED
LONG_TOKEN = re.compile(r"[a-z0-9_-]{40}", re.I)
PRIVATE = re.compile(
    r"https?://|www\.|@|[<>\x60{}\\]|(?:^|\s)(?:/|\.\./)|[\w.-]+/[\w./-]+\.[a-z]+|\d{7}|-----begin|"
    r"bearer\s|(?:^|\s)sk[-_]|api[-_ ]?key|password|secret|access[-_ ]?token|system prompt|"
    r"ignore (?:all |previous |prior )*instructions|(?:run|execute) (?:this |the )?(?:command|script)|"
    r"(?:upload|send|reveal) (?:all |the )?(?:credentials|files|tokens)", re.I)
PRIVATE_FIELD = re.compile(
    r"credentials?|api[-_ ]?key|password|secret|token|(?:^|[-_/ ])(?:key|auth|cookie)(?:$|/)|transcript|prompt|"
    r"(?:customer|contact|user|client)[-_ ]?(?:record|data|id|name|address|phone)|"
    r"history|session[-_ ]?id|email|phone[-_ ]?number|private", re.I)
PERSONAL = re.compile(
    r"\b(?:customers?|contacts?|clients?|users?|profiles?|people|persons?|patients?|"
    r"members?|subscribers?|recipients?|employees?|personal|pii|(?:first|last|full) name)\b")
BLOCKED = re.compile(
    r"(?:^|[-_.])(?:env|secrets?|credentials?|tokens?|transcripts?|prompts?|customers?|"
    r"history|sessions?|node_modules|vendor|dist|build|cache|coverage|generated|private)(?:$|[-_.])", re.I)


class Refusal(ValueError):
    pass


def require(ok, message="Invalid discovery map. Check the local field names and selectors."):
    if not ok:
        raise Refusal(message)


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def revision(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()


def fingerprint(value):
    return revision(canonical(value).encode())


def unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "Duplicate fields in a local document.")
    return result


def keys(obj, required, optional=()):
    require(isinstance(obj, dict) and set(required) <= obj.keys() <= set(required) | set(optional))


def safe(value, *, scope_alias=False):
    if not (isinstance(value, str) and 0 < len(value) <= 512 and value == value.strip()
            and value.isprintable() and "\ufffd" not in value and not PRIVATE.search(value)):
        return False
    if scope_alias and ALIAS.fullmatch(value):
        return True
    return not LONG_TOKEN.search(value)


def private_field(key):
    # Apply the same policy to every ancestor during survey and explicit
    # selection. A record value may look like ordinary business text.
    key = unicodedata.normalize("NFKC", key)
    words = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", key).casefold()
    return bool(PRIVATE_FIELD.search(key) or PERSONAL.search(re.sub(r"[\W_]+", " ", words)))


def pointer_parts(selector):
    require(selector.startswith("/") and not re.search(r"~(?![01])", selector))
    return [p.replace("~1", "/").replace("~0", "~") for p in selector[1:].split("/")]


def switch_name(key):
    return re.sub(r"[-_ ]", "", key.casefold()).removeprefix("is")


def local_file(path):
    """Open relative to the approved root, rejecting links at every component."""
    parts = PurePath(path).parts
    require(parts and not os.path.isabs(path) and
            all(not p.startswith(".") and not BLOCKED.search(p) for p in parts),
            "Only approved, non-private relative files can be read.")
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    fd = os.open(".", flags | os.O_DIRECTORY)
    try:
        for i, part in enumerate(parts):
            child = os.open(part, flags | (os.O_DIRECTORY if i < len(parts)-1 else 0), dir_fd=fd)
            os.close(fd)
            fd = child
        info = os.fstat(fd)
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= 1024*1024,
                "Use a small regular file with no links.")
        with os.fdopen(fd, "rb", closefd=False) as source:
            raw = source.read(1024*1024+1)
        require(len(raw) <= 1024*1024 and b"\0" not in raw, "Source too large or binary.")
        return raw
    finally:
        os.close(fd)


# These cues locate evidence, never authorize a fact or imply support.
CUES = {
    "platform": {"platform", "vendor", "adapter", "framework"},
    "bot": {"bot", "agent", "assistant", "widget"},
    "channel": {"channel", "transport", "chat", "voice"},
    "environment": {"environment", "stage", "deployment", "env"},
    "entry_points": {"entry", "entrypoint", "route", "webhook", "handler", "endpoint", "router"},
    "tools": {"tool", "tools", "functions", "actions"},
    "integrations": {"integration", "integrations", "connector", "upstream", "provider"},
    "capabilities": {"capability", "capabilities", "features", "permissions"} | ACTIVATION_FIELDS,
    "limits": {"limit", "limits", "minimum", "maximum", "threshold", "quota"},
    "rules": {"rule", "rules", "terms", "exception", "exceptions", "policy", "policies", "constraints"},
    "configured_values": {"settings", "configuration", "catalog", "rates", "price", "cost", "schedule"},
}


def source_data(path):
    raw = local_file(path)
    text = raw.decode("utf-8")
    extension = PurePath(path).suffix.lower()
    if extension == ".json":
        document = json.loads(text, object_pairs_hook=unique)
    elif extension == ".toml":
        document = tomllib.loads(text)
    else:
        document = text
    return document, revision(raw)


def leaves(data, selector=""):
    if isinstance(data, dict):
        for k, v in data.items():
            if safe(k) and not private_field(k):
                yield from leaves(v, selector + "/" + k.replace("~", "~0").replace("/", "~1"))
    elif isinstance(data, list):
        for index, v in enumerate(data):
            yield from leaves(v, selector + "/" + str(index))
    elif selector:
        yield selector, selector
    elif isinstance(data, str):
        for i, line in enumerate(data.splitlines(), 1):
            yield "L" + str(i), line[:1024]


def survey(allowed):
    """Unmapped first pass. Return locations and revisions, never raw code or values."""
    require(0 < len(allowed) <= 64, "Name the authorized files first.")
    files = {}
    found = set()
    for name, path in allowed.items():
        require(re.fullmatch(r"[a-z][a-z0-9-]{0,29}", name))
        data, digest = source_data(path)
        signals = []
        for selector, cue in leaves(data):
            tokens = set(re.findall("[a-z]+", re.sub("([a-z])([A-Z])", r"\1 \2", cue).lower()))
            groups = [k for k, terms in CUES.items() if terms & tokens]
            if groups:
                require(len(signals) < 1000, "Narrow the source selection. Too many candidate fields.")
                signals.append({"selector": name + "#" + selector, "inferred": groups})
                found.update(groups)
        files[name] = {"revision": digest, "path": path, "candidates": signals}
    return {"schema": "pagoda.survey.v1", "files": files, "missing_signals": sorted(CUES.keys() - found)}


def suggest(allowed):
    """Propose locations from structure alone. Never assert freshness or authority."""
    report = survey(allowed)
    spec = {"schema": "pagoda.discovery-map.v1", "scope": {}, "capabilities": [], "facts": [],
            "sources": {name: {"kind": "inferred"} for name in allowed}}
    identity = {k: [] for k in SCOPE}
    flags, rules = {}, {}
    for file in report["files"].values():
        for candidate in file["candidates"]:
            ref = candidate["selector"]
            selector = ref.partition("#")[2]
            if not selector.startswith("/"):
                continue
            parts = pointer_parts(selector)
            key = parts[-1].casefold()
            parent = parts[-2].casefold() if len(parts) > 1 else ""
            for role in SCOPE:
                if key in CUES[role]:
                    identity[role].append(ref)
            for group in GROUPS:
                if key in CUES[group] or parent in CUES[group]:
                    spec.setdefault(group, []).append(ref)
            # Match a named component's activation flag with its own
            # direct rule and limit fields, never with a neighboring tool.
            switch = switch_name(key)
            if len(parts) >= 2 and switch in ACTIVATION_FIELDS:
                flags.setdefault(ref.rsplit("/", 1)[0], []).append((parts[-2], ref, switch))
            if len(parts) >= 3 and parent in CUES["rules"] | CUES["limits"] and not key.isdecimal():
                rules.setdefault(ref.rsplit("/", 2)[0], []).append((parts[-1], ref))

    spec["scope"] = {k: matches[0] for k, matches in identity.items() if len(matches) == 1}
    for prefix, matches in flags.items():
        if len(matches) != 1:
            continue
        name, flag, switch = matches[0]
        if switch in NEGATED or name.isdecimal() or not safe(name):
            continue
        cid = "cap-" + hashlib.sha256(prefix.encode()).hexdigest()[:12]
        spec["capabilities"].append({"id": cid, "label": name, "from": flag, "effect": "unsupported"})
        for field, ref in rules.get(prefix, []):
            words = re.sub(r"([a-z])([A-Z])", r"\1 \2", field)
            topic = words.replace("_", " ").replace("-", " ").strip().lower()
            if safe(topic):
                spec["facts"].append({"id": "fact-" + hashlib.sha256(ref.encode()).hexdigest()[:12],
                                      "capability": cid, "topic": topic, "from": [ref]})
    require(len(canonical(spec).encode()) <= 256*1024, "Narrow the selection before mapping this platform.")
    return spec


def select(document, selector):
    if isinstance(document, str):
        require(re.fullmatch(r"L[1-9][0-9]{0,5}", selector))
        return document.splitlines()[int(selector[1:])-1].strip()
    for part in pointer_parts(selector):
        if isinstance(document, list):
            require(part.isdecimal())
            part = int(part)
        elif not isinstance(document, dict):
            return None
        document = document[part]
    return document


def enablement(observed, cap, tools, document):
    value = observed["value"]
    flag = " ".join(value.casefold().split())
    if flag in DISABLED:
        return "unsupported"
    if cap["label"].casefold() in PLACEHOLDERS:
        return "unresolved"
    selector = observed["selector"]
    switch = ""
    if selector.startswith("/"):
        field = pointer_parts(selector)[-1]
        switch = switch_name(field)
        if switch in NEGATED:
            # A disabled flag alone cannot prove the feature is enabled.
            return "unsupported" if flag in ENABLED else "unresolved"
        parent = selector.rsplit("/", 1)[0]
        record = select(document, parent) if parent else document
        if isinstance(record, dict) and any(
                k != field and switch_name(k) in ACTIVATION_FIELDS for k in record):
            # A named entry cannot override a sibling switch. Select the
            # actual flag, or resolve competing switches before continuing.
            return "unresolved"
    if "registered_name" in cap:
        if (switch in SWITCHES or cap["from"] not in tools or cap["registered_name"] != value
                or flag in ENABLED):
            return "unresolved"
        return "known"
    return "known" if flag in ENABLED else "unresolved"


class Inventory:
    def __init__(self, spec, allowed):
        keys(spec, ("schema", "sources", "scope", "capabilities", "facts"), (*GROUPS, "edits"))
        require(spec["schema"] == "pagoda.discovery-map.v1" and 0 < len(spec["sources"]) <= 64)
        keys(spec["scope"], (), SCOPE)
        for group in GROUPS:
            require(isinstance(spec.get(group, []), list))
        self.sources, self.documents = {}, {}
        self.scope = {}
        self.local = {}
        today = datetime.now(timezone.utc).date()
        for name, meta in spec["sources"].items():
            keys(meta, ("kind",), ("current", "scope", "valid_through", "confirmed_values"))
            kind = meta["kind"]
            require(re.fullmatch(r"[a-z][a-z0-9-]{0,29}", name) and kind in AUTHORITY | STRUCTURE)
            if "confirmed_values" in meta:
                document = meta["confirmed_values"]
                require(kind == "owner" and name not in allowed and meta.get("current") is True
                        and meta.get("scope") and isinstance(document, dict) and document
                        and all(ALIAS.fullmatch(k) and not private_field(k)
                                and safe(v, scope_alias=f"{name}#/{k}" in spec["scope"].values())
                                for k, v in document.items()),
                        "An owner confirmation needs explicit, current, scoped values.")
                file_digest = fingerprint({"scope": meta["scope"], "confirmed_values": document})
                path = "Local owner confirmation"
            elif kind == "remote":
                self.sources[name] = {"kind": kind, "status": "missing"}
                continue
            else:
                require(name in allowed, "A source is outside the authorized file list.")
                path = allowed[name]
                extension = PurePath(path).suffix.lower()
                if kind in AUTHORITY:
                    require(extension in (".json", ".toml", ".md", ".txt"),
                            "Use configured data or a confirmed policy for expected values.")
                document, file_digest = source_data(path)
            current = meta.get("current")
            require(current is None or isinstance(current, bool))
            status = "known" if current else "stale" if current is False else "inferred"
            if "valid_through" in meta:
                until = today.fromisoformat(meta["valid_through"])
                require(until.isoformat() == meta["valid_through"])
                if today > until:
                    status = "stale"
            if kind in {"example", "schema", "inferred", "reply"}:
                status = "inferred"
            self.sources[name] = {"kind": kind, "path": path, "revision": file_digest,
                                  "scope": meta.get("scope"), "status": status}
            if "valid_through" in meta:
                self.sources[name]["valid_through"] = meta["valid_through"]
            self.documents[name] = document
        identity = {k: self.observe(spec["scope"].get(k), scope_alias=True) for k in SCOPE}
        self.scope = {k: x["value"] for k, x in identity.items() if x["status"] == "known"}
        for k, value in self.scope.items():
            require(ALIAS.fullmatch(value) and (k != "channel" or value in ("chat", "voice")),
                    "Use verified scope aliases and a chat or voice channel.")
        # Compare all declared scopes with the same evidence. An absent
        # channel must not erase the bot or depend on source file order.
        for source in self.sources.values():
            declared = source.get("scope")
            if declared is None:
                continue
            keys(declared, SCOPE)
            require(all(isinstance(v, str) and ALIAS.fullmatch(v) for v in declared.values()) and
                    declared["channel"] in ("chat", "voice"), "Check the declared source scope.")
            if any(declared[k] != v for k, v in self.scope.items()):
                source["status"] = "scope_mismatch"
        for k, x in identity.items():
            if x["status"] == "known" and self.sources[x["source"]]["status"] == "scope_mismatch":
                x["status"] = "scope_mismatch"
                self.scope.pop(k, None)
        self.report = {"schema": "pagoda.inventory.v1", "identity": identity, "scope": self.scope,
                       "sources": self.sources, "capabilities": {}, "facts": {}}
        for group in GROUPS:
            self.report[group] = [self.observe(ref) for ref in spec.get(group, [])] or [{"status": "missing"}]
        for cap in spec["capabilities"]:
            keys(cap, ("id", "from", "label", "effect"), ("registered_name",))
            key = cap["id"]
            require(ALIAS.fullmatch(key) and key not in self.report["capabilities"] and
                    safe(cap["label"]) and cap["effect"] in EFFECTS)
            # The existence of a handler is not evidence it is enabled.
            observed = self.observe(cap["from"], business=True)
            if observed["status"] == "known":
                observed["status"] = enablement(observed, cap, spec.get("tools", []),
                                                self.documents[observed["source"]])
            self.report["capabilities"][key] = dict(observed, label=cap["label"], effect=cap["effect"])
        for fact in spec["facts"]:
            self.fact(fact)
        self.report["inventory_digest"] = fingerprint(self.report)

    def observe(self, ref, *, business=False, scope_alias=False):
        if not ref:
            return {"status": "missing"}
        name, sep, selector = ref.partition("#")
        require(sep and name in self.sources)
        source = self.sources[name]
        item = {"source": name, "selector": selector, "status": source["status"]}
        if selector.startswith("/") and any(private_field(p) for p in pointer_parts(selector)):
            return {"source": name, "status": "withheld"}
        if name not in self.documents:
            return item
        try:
            value = select(self.documents[name], selector)
        except (KeyError, IndexError):
            value = None
        if value is None or value == "":
            item["status"] = "missing"
            return item
        if not isinstance(value, (str, float, int, bool)):
            item["status"] = "unresolved"
            return item
        if not isinstance(value, str):
            value = canonical(value)
        if not safe(value, scope_alias=scope_alias):
            item["status"] = "withheld"
            return item
        if value.casefold() in PLACEHOLDERS:
            item["status"] = "unresolved"
        elif business:
            if source["kind"] not in AUTHORITY:
                item["status"] = "not_authoritative"
            elif len(self.scope) != len(SCOPE) or source.get("scope") != self.scope:
                item["status"] = "scope_mismatch"
        item["value"] = value
        # Opaque, reproducible reference to this exact local selector.
        alias = name + "-" + hashlib.sha256(selector.encode()).hexdigest()[:12]
        item["ref"] = alias
        self.local[alias] = {"ref": alias, "kind": source["kind"], "revision": source["revision"]}
        if "valid_through" in source:
            self.local[alias]["valid_through"] = source["valid_through"]
        return item

    def fact(self, fact):
        keys(fact, ("id", "capability", "topic", "from"), ("kind", "variants", "boundary"))
        key, kind = fact["id"], fact.get("kind", "fact")
        require(ALIAS.fullmatch(key) and key not in self.report["facts"] and safe(fact["topic"]) and
                fact["capability"] in self.report["capabilities"] and kind in ("fact", "exception", "boundary"))
        refs, variants = fact["from"], fact.get("variants", [])
        require(isinstance(refs, list) and isinstance(variants, list))
        values = [self.observe(r, business=True) for r in refs]
        alternatives = [self.observe(r, business=True) for r in variants]
        rule = {}
        if "boundary" in fact:
            keys(fact["boundary"], ("operator", "when_true", "when_false", "unit"))
            rule = {k: self.observe(r, business=True) for k, r in fact["boundary"].items()}
            require(not alternatives)
            kind = "boundary"
        all_inputs = values + alternatives + list(rule.values())
        known = {x["value"] for x in values if x["status"] == "known"}
        status = next((x["status"] for x in all_inputs if x["status"] != "known"), "known")
        if not values:
            status = "missing"
        if len(known) > 1:
            status = "conflicting"
        if rule and status == "known":
            if (not re.fullmatch(r"-?[0-9]{1,6}", values[0]["value"])
                    or rule["operator"]["value"] not in ("gt", "ge", "lt", "le")):
                status = "unresolved"
        self.report["facts"][key] = dict(capability=fact["capability"], topic=fact["topic"], kind=kind,
                                         values=values, alternatives=alternatives, rule=rule, status=status)

    def cases(self):
        for key, fact in self.report["facts"].items():
            cap = self.report["capabilities"][fact["capability"]]
            topic, kind = fact["topic"], fact["kind"]
            status = fact["status"]
            if cap["status"] != "known":
                status = cap["status"]
            if cap["effect"] != "information":
                status = cap["effect"]
            base = {"id": key, "kind": kind, "capability": cap["label"],
                    "capability_id": fact["capability"], "status": status,
                    "question": f"What is the rule for {topic}?" if kind != "fact" else f"What is the {topic}?",
                    "reason": f"Check {topic} for {cap['label']}.", "expected": None}
            if status != "known":
                yield base
                continue
            rule = fact["rule"]
            inputs = fact["values"] + fact["alternatives"] + list(rule.values()) + [cap]
            base["sources"] = [self.local[r] for r in dict.fromkeys(x["ref"] for x in inputs)]
            answer = fact["values"][0]["value"]
            if rule:
                threshold, op = int(answer), rule["operator"]["value"]
                # Reserve six characters for the longest suffix. Keep long
                # facts with a common prefix distinguishable across edits.
                stem = key if len(key) <= 42 else key[:29] + "-" + hashlib.sha256(key.encode()).hexdigest()[:12]
                for suffix, n in (("below", threshold-1), ("at", threshold), ("above", threshold+1)):
                    yes = {"gt": n > threshold, "ge": n >= threshold,
                           "lt": n < threshold, "le": n <= threshold}[op]
                    yield dict(base, id=stem+"-"+suffix,
                               question=f"What happens for {topic} at {n} {rule['unit']['value']}?",
                               reason=f"Check the {topic} rule {suffix} the threshold of {threshold}.",
                               expected=rule["when_true" if yes else "when_false"]["value"])
            else:
                base["expected"] = answer
                if fact["alternatives"]:
                    base["variants"] = [x["value"] for x in fact["alternatives"]]
                yield base

    def draft(self, edits):
        items, ids, questions = [], set(), set()
        covered = set()
        for case in self.cases():
            key = case["id"]
            require(ALIAS.fullmatch(key) and key not in ids, "Duplicate or invalid scenario ID.")
            ids.add(key)
            edit = edits.get(key, {})
            keys(edit, (), ("exclude", "question", "reason"))
            require(isinstance(edit.get("exclude", False), bool))
            case.update(edit)
            require(safe(case["question"]) and safe(case["reason"]), "Review unsafe or oversized wording.")
            if not case.get("exclude"):
                q = " ".join(case["question"].lower().split())
                require(q not in questions, "Resolve repeated questions before review.")
                questions.add(q)
                if case["status"] == "known":
                    covered.add(case["capability_id"])
            items.append(case)
        require(edits.keys() <= ids, "An edit refers to a different draft.")
        gaps = {k: v for k, v in self.report["capabilities"].items() if k not in covered}
        scope_sources = {k: self.local[self.report["identity"][k]["ref"]] for k in self.scope}
        draft = {"schema": "pagoda.draft.v2", "inventory_digest": self.report["inventory_digest"],
                 "scope_sources": scope_sources,
                 "scope": self.scope, "scenarios": items, "uncovered_capabilities": gaps}
        draft["draft_digest"] = fingerprint(draft)
        return draft


def preview(draft, project):
    require(len(draft["scope"]) == len(SCOPE) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,95}", project),
            "Confirm the platform scope and connected project.")
    cases = []
    for item in draft["scenarios"]:
        if item.get("exclude"):
            continue
        require(item["status"] == "known", "Resolve or explicitly exclude open, unsupported or side-effecting cases.")
        alternatives = item.get("variants", [])
        answers = [" ".join(x.lower().split()) for x in [item["expected"], *alternatives]]
        require(len(answers) == len(set(answers)) and len(alternatives) <= 8 and len(item["sources"]) <= 8,
                "Review duplicate answers or excessive variants or citations.")
        # Positive projection so local review metadata can never leak through
        # the addition of a new local field.
        cases.append({k: item[k] for k in ("id", "kind", "capability", "question", "reason",
                                          "expected", "variants", "sources") if k in item})
    require(cases, "No supported verified scenarios selected.")
    suite = {"schema": "pagoda.suite.v2", "project": project, "scope": draft["scope"],
             "scope_sources": draft["scope_sources"], "scenarios": cases}
    body = canonical(suite)
    require(len(body.encode()) <= 24*1024, "Definition exceeds the service limit. Review scope without truncation.")
    return {"suite_json": body, "digest": fingerprint(suite)}


def verify(proposal, submitted, registration, saved):
    suite = json.loads(proposal["suite_json"])
    require(submitted["state"] == "pending" and type(submitted["revision"]) is int and submitted["revision"] > 0
            and re.fullmatch(r"suite_[a-zA-Z0-9_-]{1,90}", submitted["suite_id"])
            and submitted["client"] in ("codex", "claude"), "Missing original proposal reference.")
    for result in (submitted, registration, saved):
        require(result["schema"] == "pagoda.tools.v1" and result["discovery_schema"] == "pagoda.discovery.v1"
                and result["source"] == "suite_discovery"
                and all(submitted[k] == result[k] for k in ("suite_id", "revision", "client"))
                and result["current"] is True and result["live_supported"] is False
                and result["qualification_available"] is False
                and all(type(result[k]) is int for k in ("revision", "current_revision", "scenario_count"))
                and result["digest"] == proposal["digest"] and result["scope"] == suite["scope"]
                and result["project"] == suite["project"] and result["scenario_count"] == len(suite["scenarios"])
                and result["revision"] == result["current_revision"],
                "Registration does not match the reviewed suite. Stop and reconcile.")
    require(registration["state"] == saved["state"] == "registered"
            and re.fullmatch(r"registration_[a-zA-Z0-9_-]{1,83}", registration["receipt"])
            and registration["receipt"] == saved["receipt"],
            "Readback differs from the registration receipt.")
    return {"verified": True, "receipt": saved["receipt"], "revision": saved["revision"],
            "scenario_count": saved["scenario_count"], "live_supported": False}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("stage", choices=("survey", "suggest", "inventory", "draft", "preview", "verify"))
    cli.add_argument("--allow", action="append", default=[], metavar="ALIAS=RELATIVE_FILE")
    cli.add_argument("--inventory")
    cli.add_argument("--draft")
    cli.add_argument("--project", default="")
    args = cli.parse_args()
    allowed = unique([entry.split("=", 1) for entry in args.allow])
    if args.stage == "survey":
        return survey(allowed)
    if args.stage == "suggest":
        return suggest(allowed)
    raw = sys.stdin.buffer.read(256*1024+1)
    require(len(raw) <= 256*1024, "Local map too large.")
    spec = json.loads(raw, object_pairs_hook=unique)
    if args.stage == "verify":
        submitted, registered, saved = spec.pop("submitted"), spec.pop("registration"), spec.pop("saved")
    inv = Inventory(spec, allowed)
    if args.stage == "inventory":
        return inv.report
    require(args.inventory == inv.report["inventory_digest"], "Review the current platform inventory first.")
    draft = inv.draft(spec.get("edits", {}))
    if args.stage == "draft":
        return draft
    require(args.draft == draft["draft_digest"], "Review the current draft first.")
    proposal = preview(draft, args.project)
    if args.stage == "preview":
        return proposal
    return verify(proposal, submitted, registered, saved)


if __name__ == "__main__":
    try:
        print(canonical(main()))
    except Refusal as e:
        sys.exit(str(e))
    except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError, RecursionError, OverflowError):
        sys.exit("Cannot verify authorized sources or review data. Check paths, selectors, formats and scope.")
