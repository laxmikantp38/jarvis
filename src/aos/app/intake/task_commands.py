"""`tasks` lists the open ones, grouped by workspace; `done <n>` completes one."""

from __future__ import annotations

from datetime import datetime

from aos.ports.persistence.work import TaskRepository


def open_tasks_reply(tasks: TaskRepository) -> str:
    open_tasks = tasks.open_tasks()
    if not open_tasks:
        return "Nothing open."
    by_project: dict[str, list[str]] = {}
    for index, task in enumerate(open_tasks, 1):
        by_project.setdefault(task.project_key, []).append(f"{index}. {task.title}")
    blocks = [f"{key}:" + chr(10) + chr(10).join(lines) for key, lines in by_project.items()]
    return (chr(10) + chr(10)).join(blocks)


def complete_reply(tasks: TaskRepository, reference: str, now: datetime) -> str:
    open_tasks = tasks.open_tasks()
    try:
        task = open_tasks[int(reference) - 1]
    except (ValueError, IndexError):
        return "Which one? Use the number from 'tasks'."
    tasks.save(task.completed(now))
    return f"Done: {task.title}"
