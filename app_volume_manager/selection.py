"""Decide what applying or removing a volume for the checked rows should change."""

from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass

import psutil

from app_volume_manager.process_list import ProcessRow
from app_volume_manager.rules import AppRule

# A temporary target is keyed by (process id, lowercase executable name).
TargetKey = tuple[int, str]


def target_key(row: ProcessRow) -> TargetKey:
    return row.process_id, row.executable.casefold()


class TemporaryTargets:
    """Volume targets that last only while the targeted process instance runs."""

    def __init__(self) -> None:
        self._entries: dict[TargetKey, tuple[int, psutil.Process]] = {}

    def add(self, key: TargetKey, target: int, process: psutil.Process) -> None:
        self._entries[key] = (target, process)

    def get(self, key: TargetKey) -> int | None:
        entry = self._entries.get(key)
        return entry[0] if entry is not None else None

    def __contains__(self, key: TargetKey) -> bool:
        return key in self._entries

    def discard(self, keys: Iterable[TargetKey]) -> None:
        for key in keys:
            self._entries.pop(key, None)

    def discard_app(self, executable: str) -> None:
        """Forget every target for an app, so that a new app-wide rule takes over."""
        self.discard([key for key in self._entries if key[1] == executable.casefold()])

    def prune(self) -> dict[TargetKey, int]:
        """Forget targets whose process has exited, and return the remaining ones."""
        live = {}
        for key, (target, process) in list(self._entries.items()):
            if process.is_running():
                live[key] = target
            else:
                del self._entries[key]
        return live


def identify_processes(start_times: Mapping[TargetKey, float | None]) -> dict[TargetKey, psutil.Process]:
    """Check that each selected process still matches the displayed instance."""
    processes = {}
    for key, started in start_times.items():
        pid, _ = key
        if started is None:
            raise psutil.AccessDenied(pid)
        process = psutil.Process(pid)
        if process.create_time() != started or not process.is_running():
            raise psutil.NoSuchProcess(pid)
        processes[key] = process
    return processes


@dataclass(frozen=True)
class ApplyPlan:
    rules: list[AppRule]
    persistent_count: int
    temporary_starts: dict[TargetKey, float | None]
    superseded_keys: frozenset[TargetKey]
    superseded_apps: frozenset[str]


def plan_apply(
    selected: list[ProcessRow],
    all_rows: Mapping[str, ProcessRow],
    rules: Iterable[AppRule],
    target: int,
    confirm_profile: Callable[[ProcessRow, int], bool],
) -> ApplyPlan:
    """Work out the rules to save and the processes to target for this run only.

    `confirm_profile(row, matching_count)` is asked when a profile rule would
    also reach running processes that were not checked.
    """
    updated = {rule.key: rule for rule in rules}
    persistent_count = 0
    saved_signatures: set[str] = set()
    saved_apps: set[str] = set()
    active_rows = [row for row in selected if row.active and row.process_id is not None]
    saved_rows = [row for row in selected if not row.active and row.rule is not None]

    # Editing a saved row preserves whether its rule targets the whole app
    # or a repeatable process profile, and switches a disabled rule back on.
    for row in saved_rows:
        old_rule = row.rule
        updated[old_rule.key] = AppRule(
            old_rule.executable,
            target,
            True,
            process_signature=old_rule.process_signature,
            process_role=old_rule.process_role,
        )
        persistent_count += 1
        if old_rule.is_process_specific:
            saved_signatures.add(old_rule.process_signature)
        else:
            saved_apps.add(old_rule.executable)

    running_counts = Counter(
        row.process_signature for row in all_rows.values()
        if row.active and row.process_id is not None and row.process_signature
    )
    selected_counts = Counter(row.process_signature for row in active_rows if row.process_signature)

    temporary_rows: list[ProcessRow] = []
    handled_signatures: set[str] = set()
    for row in active_rows:
        signature = row.process_signature
        if not signature:
            temporary_rows.append(row)
            continue
        if signature in handled_signatures:
            continue
        handled_signatures.add(signature)

        matching_count = running_counts[signature]
        save_for_role = selected_counts[signature] >= matching_count or confirm_profile(row, matching_count)
        if save_for_role:
            profile_rule = AppRule(
                row.executable,
                target,
                True,
                process_signature=signature,
                process_role=row.process_role,
            )
            updated[profile_rule.key] = profile_rule
            persistent_count += 1
            saved_signatures.add(signature)
        else:
            temporary_rows.extend(candidate for candidate in active_rows if candidate.process_signature == signature)

    temporary_starts = {target_key(row): row.process_started_at for row in temporary_rows}

    superseded = frozenset(
        target_key(row) for row in all_rows.values()
        if row.process_id is not None and row.process_signature in saved_signatures
    )
    new_rules = sorted(updated.values(), key=lambda rule: (rule.executable.casefold(), rule.key))
    return ApplyPlan(new_rules, persistent_count, temporary_starts, superseded, frozenset(saved_apps))


@dataclass(frozen=True)
class RemovalPlan:
    rules: tuple[AppRule, ...]
    temporary_keys: frozenset[TargetKey]

    @property
    def is_empty(self) -> bool:
        return not self.rules and not self.temporary_keys

    def descriptions(self) -> list[str]:
        lines = [f"{executable} (PID {pid}) — temporary target" for pid, executable in sorted(self.temporary_keys)]
        for rule in self.rules:
            if rule.is_process_specific:
                lines.append(f"{rule.executable} — matching process profile only")
            else:
                lines.append(f"{rule.executable} — all processes using this app")
        return sorted(lines, key=str.casefold)


def plan_removal(selected: Iterable[ProcessRow], temporary: TemporaryTargets) -> RemovalPlan:
    rows = list(selected)
    rules = {row.rule.key: row.rule for row in rows if row.rule is not None}
    temporary_keys = frozenset(key for key in map(target_key, rows) if key in temporary)
    return RemovalPlan(tuple(rules.values()), temporary_keys)
