"""Build process-instance rows from live Windows audio sessions and saved rules."""

from collections.abc import Iterable
from dataclasses import dataclass

from app_volume_manager.rules import AppRule, resolve_rule, split_rules
from app_volume_manager.volume_service import AudioSession


@dataclass(frozen=True)
class ProcessRow:
    """One live process instance, or a saved rule waiting for a matching session."""

    row_id: str
    executable: str
    process_id: int | None
    session_count: int
    current_volumes: tuple[int, ...]
    rule: AppRule | None
    active: bool
    process_signature: str | None = None
    process_role: str = "Unknown role"
    session_details: tuple[str, ...] = ()
    process_started_at: float | None = None


def build_process_rows(
    sessions: Iterable[AudioSession], rules: Iterable[AppRule]
) -> list[ProcessRow]:
    """Group sessions by process ID, not just by executable name.

    A saved process-role rule takes precedence over an app-wide rule. Rows for
    closed processes remain visible so saved rules are easy to find and change.
    """
    rule_list = list(rules)
    app_rules, process_rules = split_rules(rule_list)

    groups: dict[tuple[str, int | None, float | None, str], list[AudioSession]] = {}
    for session in sessions:
        executable_key = session.executable.casefold()
        process_id = session.process_id
        fallback = "" if process_id is not None else session.session_id
        key = (executable_key, process_id, session.process_started_at, fallback)
        groups.setdefault(key, []).append(session)

    rows: list[ProcessRow] = []
    active_executables: set[str] = set()
    active_signatures: set[str] = set()
    for (executable_key, process_id, started, fallback), grouped in groups.items():
        executable = grouped[0].executable
        active_executables.add(executable_key)
        signatures = {item.process_signature for item in grouped if item.process_signature}
        signature = next(iter(signatures)) if len(signatures) == 1 else None
        if signature:
            active_signatures.add(signature)
        rule = resolve_rule(executable, signature, app_rules, process_rules)
        volumes = tuple(sorted({
            int(item.current_volume)
            for item in grouped
            if item.current_volume is not None
        }))
        roles = {item.process_role for item in grouped if item.process_role}
        role = next(iter(roles)) if len(roles) == 1 else "Multiple process roles"
        details = sorted({
            " — ".join(part for part in (item.session_name, item.device_name) if part)
            for item in grouped
            if item.session_name or item.device_name
        })
        identity = str(process_id) if process_id is not None else fallback
        if started is not None:
            identity = f"{identity}:{started}"
        rows.append(
            ProcessRow(
                row_id=f"process:{executable_key}:{identity}",
                executable=executable,
                process_id=process_id,
                session_count=len(grouped),
                current_volumes=volumes,
                rule=rule,
                active=True,
                process_signature=signature,
                process_role=role,
                session_details=tuple(details),
                process_started_at=started,
            )
        )

    for rule in rule_list:
        if rule.is_process_specific:
            if rule.process_signature in active_signatures:
                continue
            rows.append(
                ProcessRow(
                    row_id=f"rule:{rule.key}",
                    executable=rule.executable,
                    process_id=None,
                    session_count=0,
                    current_volumes=(),
                    rule=rule,
                    active=False,
                    process_signature=rule.process_signature,
                    process_role=rule.process_role or "Saved process role",
                )
            )
        elif rule.executable.casefold() not in active_executables:
            rows.append(
                ProcessRow(
                    row_id=f"rule:{rule.key}",
                    executable=rule.executable,
                    process_id=None,
                    session_count=0,
                    current_volumes=(),
                    rule=rule,
                    active=False,
                )
            )

    return sorted(
        rows,
        key=lambda row: (
            not row.active,
            row.executable.casefold(),
            row.process_id if row.process_id is not None else -1,
            row.process_role.casefold(),
        ),
    )


def row_matches_search(row: ProcessRow, query: str) -> bool:
    """Case-insensitively match each search term against process details."""
    terms = query.casefold().split()
    if not terms:
        return True

    searchable_fields = [
        row.executable,
        row.process_role,
        "active" if row.active else "waiting",
        str(row.process_id) if row.process_id is not None else "",
        str(row.session_count),
        *(str(volume) for volume in row.current_volumes),
        *row.session_details,
    ]
    if row.rule is not None:
        searchable_fields.extend((
            str(row.rule.volume),
            "enabled" if row.rule.enabled else "disabled",
            "process profile" if row.rule.is_process_specific else "app rule",
        ))
    searchable_text = " ".join(searchable_fields).casefold()
    return all(term in searchable_text for term in terms)


def row_values(row: ProcessRow, checked: bool, temporary_target: int | None) -> tuple[str, ...]:
    """Return the table cells for a row, in column order."""
    if row.current_volumes:
        current_volume = f"{row.current_volumes[0]}%" if len(row.current_volumes) == 1 else "Mixed"
    else:
        current_volume = "—"
    target = (
        f"{temporary_target}%" if temporary_target is not None
        else f"{row.rule.volume}%" if row.rule is not None
        else "—"
    )
    if not row.active:
        if row.rule and not row.rule.enabled:
            status = "Saved rule disabled"
        elif row.rule and row.rule.is_process_specific:
            status = "Waiting for matching profile"
        else:
            status = "Waiting for app audio"
        process_id = "—"
        session_count = "0"
    else:
        process_id = str(row.process_id) if row.process_id is not None else "Unknown"
        session_count = str(row.session_count)
        if temporary_target is not None:
            status = "Temporary process target"
        elif row.rule is None:
            status = "Not configured"
        elif not row.rule.enabled:
            status = "Rule disabled"
        elif row.rule.is_process_specific:
            status = "Saved process profile"
        else:
            status = "App rule"
    details = "; ".join(row.session_details) or "—"
    return ("☑" if checked else "☐", row.executable, process_id, session_count, details,
            current_volume, target, status)
