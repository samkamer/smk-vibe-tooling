"""Single owner of OpenCode permission policy (V1 and V2)."""

from __future__ import annotations

import fnmatch
import sys
from pathlib import Path

from .config_io import deep_merge

TOOLKIT_DIR = Path(__file__).resolve().parent.parent
POLICY_INSTRUCTION = "docs/agent-policy.md"
PROFILE_AGENTS = ("complex", "routine")

EFFECT_RANK = {"allow": 1, "ask": 2, "deny": 3}

SUDO_DENY_PATTERNS = (
    "sudo",
    "sudo *",
    "sudo -*",
    "sudo -* *",
    "env sudo *",
    "command sudo *",
    "/usr/bin/sudo *",
    "/bin/sudo *",
)

V1_PERMISSION = {
    "external_directory": "ask",
    "read": {
        "$HOME/.ssh/*": "deny",
        "$HOME/.aws/*": "deny",
        "$HOME/.gnupg/*": "deny",
        "$HOME/.config/*": "ask",
    },
    "bash": {pattern: "deny" for pattern in SUDO_DENY_PATTERNS},
    "task": {"*": "ask", "explore": "allow", "general": "deny"},
}

V1_AGENT_PROFILE_PERMISSION = {
    "edit": "allow",
    "bash": "allow",
    "task": {"*": "deny", "explore": "allow"},
}

V2_PERMISSIONS = [
    {"action": "external_directory", "resource": "*", "effect": "deny"},
    {"action": "external_directory", "resource": f"{TOOLKIT_DIR}/*", "effect": "allow"},
    {
        "action": "external_directory",
        "resource": "$HOME/.local/share/opencode/opencode.db*",
        "effect": "allow",
    },
    {"action": "read", "resource": "$HOME/.ssh/*", "effect": "deny"},
    {"action": "read", "resource": "$HOME/.aws/*", "effect": "deny"},
    {"action": "read", "resource": "$HOME/.gnupg/*", "effect": "deny"},
    *(
        {"action": "shell", "resource": pattern, "effect": "deny"}
        for pattern in SUDO_DENY_PATTERNS
    ),
    {"action": "subagent", "resource": "*", "effect": "ask"},
    {"action": "subagent", "resource": "explore", "effect": "allow"},
    {"action": "subagent", "resource": "general", "effect": "deny"},
]


def _stronger_effect(a: str, b: str) -> str:
    """Return the stronger of two effects (deny > ask > allow)."""
    return a if EFFECT_RANK.get(a, 0) >= EFFECT_RANK.get(b, 0) else b


def _effect_meets(actual: str | None, desired: str) -> bool:
    """True when actual is at least as strong as desired (unknown effects fail)."""
    if actual not in EFFECT_RANK or desired not in EFFECT_RANK:
        return False
    return EFFECT_RANK[actual] >= EFFECT_RANK[desired]


def merge_permission(base: dict, desired: dict) -> dict:
    """Merge desired permission rules into base without weakening existing values."""
    merged = dict(base)
    for key, want in desired.items():
        have = merged.get(key)
        if have is None:
            merged[key] = want
        elif isinstance(have, dict) and isinstance(want, dict):
            merged[key] = merge_permission(have, want)
        elif isinstance(have, str) and isinstance(want, str):
            merged[key] = _stronger_effect(have, want)
        elif isinstance(have, str) and isinstance(want, dict):
            merged[key] = merge_permission({"*": have}, want)
        elif isinstance(have, dict) and isinstance(want, str):
            merged[key] = merge_permission(have, {"*": want})
        else:
            merged[key] = have
    return merged


def _merge_effect_map(effect: str, desired: dict) -> dict:
    """Merge a string-form effect (deny/ask/allow) into a rule map."""
    merged: dict = {}
    for key, want in desired.items():
        if isinstance(want, dict):
            merged[key] = _merge_effect_map(effect, want)
        elif isinstance(want, str):
            merged[key] = _stronger_effect(effect, want)
        else:
            merged[key] = want
    return merged


def _merge_permission_value(existing, desired: dict) -> dict:
    if isinstance(existing, str):
        return _merge_effect_map(existing, desired)
    if isinstance(existing, dict):
        return merge_permission(existing, desired)
    return merge_permission({}, desired)


def _perm_effect(value, resource: str):
    """Effective effect for a resource given a bare string or a rule map."""
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        if resource in value:
            return value[resource]
        return value.get("*")
    return None


def add_policy_instruction(cfg: dict) -> dict:
    """Ensure the agent policy doc is referenced by the project's instructions."""
    existing = cfg.get("instructions")
    if existing is None:
        cfg["instructions"] = [POLICY_INSTRUCTION]
    elif isinstance(existing, str):
        if existing != POLICY_INSTRUCTION:
            cfg["instructions"] = [existing, POLICY_INSTRUCTION]
    elif isinstance(existing, list):
        if POLICY_INSTRUCTION not in existing:
            cfg["instructions"] = existing + [POLICY_INSTRUCTION]
    else:
        print(
            "Warning: 'instructions' is neither a string nor a list; leaving as-is.",
            file=sys.stderr,
        )
    return cfg


def _rule_matches_resource(rule: dict, resource: str) -> bool:
    pattern = rule.get("resource")
    return isinstance(pattern, str) and fnmatch.fnmatchcase(resource, pattern)


def _last_rule_effect(rules: list, action: str, resource: str) -> str | None:
    effect = None
    for rule in rules:
        if (
            isinstance(rule, dict)
            and rule.get("action") == action
            and _rule_matches_resource(rule, resource)
        ):
            effect = rule.get("effect", effect)
    return effect


def _ensure_v2_rule(rules: list, action: str, resource: str, want: str) -> None:
    """Ensure a V2 rule wins under last-match semantics without weakening stronger rules."""
    exact_effects = [
        rule.get("effect")
        for rule in rules
        if isinstance(rule, dict)
        and rule.get("action") == action
        and rule.get("resource") == resource
    ]
    if any(
        EFFECT_RANK.get(effect, 0) > EFFECT_RANK.get(want, 0)
        for effect in exact_effects
    ):
        return
    if _last_rule_effect(rules, action, resource) == want:
        return
    for index in range(len(rules) - 1, -1, -1):
        rule = rules[index]
        if (
            isinstance(rule, dict)
            and rule.get("action") == action
            and rule.get("resource") == resource
            and rule.get("effect") == want
        ):
            del rules[index]
            rules.append(rule)
            return
    rules.append({"action": action, "resource": resource, "effect": want})


def existing_profile_agents(
    cfg: dict, permission_format: str, global_cfg: dict | None = None
) -> set[str]:
    """Return profile agents present in the effective (global + local) config."""
    agents_key = "agents" if permission_format == "v2" else "agent"
    disabled_key = "disabled" if permission_format == "v2" else "disable"
    merged_agents: dict = {}
    for source in (global_cfg, cfg):
        if not isinstance(source, dict):
            continue
        agents = source.get(agents_key)
        if isinstance(agents, dict):
            merged_agents = deep_merge(merged_agents, agents)
    found: set[str] = set()
    for name in PROFILE_AGENTS:
        agent = merged_agents.get(name)
        if isinstance(agent, dict) and not agent.get(disabled_key, False):
            found.add(name)
    return found


def semantic_problems(
    resolved: dict, permission_format: str, global_cfg: dict | None = None
) -> list[str]:
    """Return a list of policy expectations the resolved config fails to meet."""
    if isinstance(global_cfg, dict) and global_cfg:
        resolved = deep_merge(global_cfg, resolved)
    problems: list[str] = []

    instructions = resolved.get("instructions")
    if isinstance(instructions, list):
        has_policy = POLICY_INSTRUCTION in instructions
    else:
        has_policy = instructions == POLICY_INSTRUCTION
    if not has_policy:
        problems.append(f"instructions missing {POLICY_INSTRUCTION}")

    secrets = ("$HOME/.ssh/*", "$HOME/.aws/*", "$HOME/.gnupg/*")

    if permission_format == "v2":
        rules = resolved.get("permissions")
        if not isinstance(rules, list):
            problems.append(
                "resolved config contains no 'permissions' container; OpenCode may "
                "have changed its config resolution output, not the toolkit policy "
                "(see docs/compatibility.md)"
            )
            return problems
        if _last_rule_effect(rules, "external_directory", "*") != "deny":
            problems.append("external_directory '*' is not denied")
        for resource in (f"{TOOLKIT_DIR}/*", "$HOME/.local/share/opencode/opencode.db*"):
            if _last_rule_effect(rules, "external_directory", resource) != "allow":
                problems.append(f"external_directory allow missing for {resource}")
        for secret in secrets:
            if _last_rule_effect(rules, "read", secret) != "deny":
                problems.append(f"read {secret} not denied")
        if _last_rule_effect(rules, "shell", "sudo *") != "deny":
            problems.append("shell 'sudo *' not denied")
        agents = resolved.get("agents") if isinstance(resolved.get("agents"), dict) else {}
        explore = agents.get("explore") if isinstance(agents.get("explore"), dict) else {}
        eperms = explore.get("permissions") if isinstance(explore.get("permissions"), list) else []
        if _last_rule_effect(eperms, "shell", "*") != "deny":
            problems.append("agents.explore shell not denied")
    else:
        raw_perm = resolved.get("permission")
        if not isinstance(raw_perm, dict):
            problems.append(
                "resolved config contains no 'permission' container; OpenCode may "
                "have changed its config resolution output, not the toolkit policy "
                "(see docs/compatibility.md)"
            )
        perm = raw_perm if isinstance(raw_perm, dict) else {}
        if perm.get("external_directory") not in ("ask", "deny"):
            problems.append("external_directory is not ask/deny")
        read = perm.get("read")
        for secret in secrets:
            if _perm_effect(read, secret) != "deny":
                problems.append(f"read {secret} not denied")
        if not _effect_meets(_perm_effect(read, "$HOME/.config/*"), "ask"):
            problems.append("read '$HOME/.config/*' is not ask/deny")
        bash = perm.get("bash")
        if _perm_effect(bash, "sudo *") != "deny":
            problems.append("bash 'sudo *' not denied")
        agents = resolved.get("agent") if isinstance(resolved.get("agent"), dict) else {}
        for name in ("complex", "routine"):
            agent = agents.get(name)
            if not isinstance(agent, dict):
                continue
            raw_aperms = agent.get("permission")
            aperms = raw_aperms if isinstance(raw_aperms, dict) else {}
            for action, want in V1_AGENT_PROFILE_PERMISSION.items():
                checks = want.items() if isinstance(want, dict) else (("*", want),)
                for resource, effect in checks:
                    if isinstance(raw_aperms, str):
                        actual = raw_aperms
                    else:
                        actual = _perm_effect(aperms.get(action), resource)
                    if not _effect_meets(actual, effect):
                        problems.append(
                            f"agent.{name} {action} '{resource}' is not {effect}"
                        )
        explore = agents.get("explore") if isinstance(agents.get("explore"), dict) else {}
        eperm = explore.get("permission") if isinstance(explore.get("permission"), dict) else {}
        if _perm_effect(eperm.get("bash"), "*") != "deny":
            problems.append("agent.explore bash not denied")

    return problems


V1_TO_V2_ACTION = {"bash": "shell", "task": "subagent"}


def _v1_permission_to_v2_rules(raw_permission) -> list[dict]:
    """Convert a V1 permission block (effect or pattern map) to V2 rules."""
    if isinstance(raw_permission, str):
        return [{"action": "*", "resource": "*", "effect": raw_permission}]
    rules: list[dict] = []
    if not isinstance(raw_permission, dict):
        return rules
    for action, value in raw_permission.items():
        v2_action = V1_TO_V2_ACTION.get(action, action)
        if isinstance(value, str):
            rules.append(
                {"action": v2_action, "resource": "*", "effect": value}
            )
        elif isinstance(value, dict):
            # V1 exact resources override "*"; emit wildcard first for V2
            # last-match ordering regardless of source dict insertion order.
            entries = sorted(value.items(), key=lambda item: item[0] != "*")
            for resource, effect in entries:
                if isinstance(effect, str):
                    rules.append(
                        {
                            "action": v2_action,
                            "resource": resource,
                            "effect": effect,
                        }
                    )
    return rules


def _merge_v2_rules(rules: list, migrated: list[dict]) -> list:
    """Merge migrated rules without weakening any already-effective rule."""
    baseline = [rule for rule in rules if isinstance(rule, dict)]
    for rule in migrated:
        action = rule["action"]
        resource = rule["resource"]
        effect = rule["effect"]
        if action == "*":
            # Keep a migrated global baseline before existing specific V2 rules
            # so it cannot override their stronger effects via last-match.
            rules.insert(0, rule)
            continue
        if resource == "*":
            # Insert before existing rules for this action so existing specific
            # rules retain precedence under last-match semantics.
            same_action = [
                index
                for index, current in enumerate(rules)
                if isinstance(current, dict) and current.get("action") == action
            ]
            if same_action:
                rules.insert(same_action[0], rule)
            else:
                rules.append(rule)
            continue
        current = _last_rule_effect(baseline, action, resource)
        if current is not None and _effect_meets(current, effect):
            continue
        _ensure_v2_rule(rules, action, resource, effect)
    return rules


def _migrate_v1_agents(legacy_agents) -> dict:
    """Convert V1 ``agent`` entries to the V2 ``agents`` shape."""
    migrated: dict = {}
    if not isinstance(legacy_agents, dict):
        return migrated
    for name, raw_agent in legacy_agents.items():
        if not isinstance(raw_agent, dict):
            migrated[name] = raw_agent
            continue
        agent = dict(raw_agent)
        raw_permission = agent.pop("permission", None)
        if "disable" in agent:
            agent["disabled"] = agent.pop("disable")
        rules = _v1_permission_to_v2_rules(raw_permission)
        if rules:
            existing = agent.get("permissions")
            agent["permissions"] = _merge_v2_rules(
                list(existing) if isinstance(existing, list) else [], rules
            )
        migrated[name] = agent
    return migrated


def apply_policy(
    cfg: dict, permission_format: str, global_cfg: dict | None = None
) -> dict:
    out = dict(cfg)
    if permission_format == "v2":
        existing = out.get("permissions")
        rules = [dict(rule) for rule in existing] if isinstance(existing, list) else []
        legacy_permission = out.pop("permission", None)
        if isinstance(legacy_permission, (dict, str)):
            rules = _merge_v2_rules(
                rules, _v1_permission_to_v2_rules(legacy_permission)
            )
        elif legacy_permission is not None:
            out["permission"] = legacy_permission
        for desired in V2_PERMISSIONS:
            _ensure_v2_rule(
                rules,
                desired["action"],
                desired["resource"],
                desired["effect"],
            )
        out["permissions"] = rules

        agents = out.get("agents") if isinstance(out.get("agents"), dict) else {}
        agents = dict(agents)
        legacy_agents = out.pop("agent", None)
        for name, legacy in _migrate_v1_agents(legacy_agents).items():
            if not isinstance(legacy, dict):
                if name not in agents:
                    agents[name] = legacy
                continue
            target = dict(agents[name]) if isinstance(agents.get(name), dict) else {}
            merged = deep_merge(legacy, target)
            if isinstance(target.get("permissions"), list) and isinstance(
                legacy.get("permissions"), list
            ):
                merged["permissions"] = _merge_v2_rules(
                    list(target["permissions"]), legacy["permissions"]
                )
            agents[name] = merged
        explore = agents.get("explore") if isinstance(agents.get("explore"), dict) else {}
        explore = dict(explore)
        perms = (
            list(explore["permissions"])
            if isinstance(explore.get("permissions"), list)
            else []
        )
        _ensure_v2_rule(perms, "shell", "*", "deny")
        explore["permissions"] = perms
        agents["explore"] = explore
        out["agents"] = agents
    else:
        existing = out.get("permission")
        out["permission"] = _merge_permission_value(existing, V1_PERMISSION)

        raw_agents = out.get("agent")
        agents = dict(raw_agents) if isinstance(raw_agents, dict) else {}
        existing_agents = existing_profile_agents(
            {"agent": agents}, "v1", global_cfg
        )
        for name in PROFILE_AGENTS:
            if name not in existing_agents:
                continue
            raw_agent = agents.get(name)
            agent_cfg = dict(raw_agent) if isinstance(raw_agent, dict) else {}
            agent_cfg["permission"] = _merge_permission_value(
                agent_cfg.get("permission"), V1_AGENT_PROFILE_PERMISSION
            )
            agents[name] = agent_cfg

        raw_explore = agents.get("explore")
        explore = dict(raw_explore) if isinstance(raw_explore, dict) else {}
        raw_perm = explore.get("permission")
        if isinstance(raw_perm, str):
            explore["permission"] = _merge_effect_map(
                raw_perm, {"bash": {"*": "deny"}}
            )
        else:
            perm = dict(raw_perm) if isinstance(raw_perm, dict) else {}
            bash_perm = perm.get("bash")
            if isinstance(bash_perm, dict):
                bash_perm = merge_permission(bash_perm, {"*": "deny"})
            elif isinstance(bash_perm, str):
                bash_perm = _stronger_effect(bash_perm, "deny")
            else:
                bash_perm = {"*": "deny"}
            perm["bash"] = bash_perm
            explore["permission"] = perm
        agents["explore"] = explore
        out["agent"] = agents

    return add_policy_instruction(out)
