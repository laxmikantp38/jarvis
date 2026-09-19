"""The MVP tool set, and the levels each one ships at.

Written out rather than discovered, because "what can this thing do" should be
answerable by reading one file. Anything not here cannot be invoked at all.

Levels are conservative on purpose. Local shell is L3 and disabled, and a tool
whose level was in any doubt got L2.
"""

from __future__ import annotations

from aos.domain.execution.permission import Level
from aos.domain.execution.registry import Registry, ToolSpec

MVP_TOOLS: tuple[ToolSpec, ...] = (
    ToolSpec(
        name="files.read",
        capability="read a file inside a configured root",
        side_effects="none",
        level=Level.OBSERVE,
        inputs=("path",),
        outputs=("content",),
        idempotent=True,
    ),
    ToolSpec(
        name="files.list",
        capability="list what is inside a configured root",
        side_effects="none",
        level=Level.OBSERVE,
        inputs=("path",),
        outputs=("entries",),
        idempotent=True,
        reads_untrusted_content=False,
    ),
    ToolSpec(
        name="repo.read",
        capability="read a repository's code and history",
        side_effects="none",
        level=Level.OBSERVE,
        inputs=("repo", "path"),
        outputs=("content",),
        idempotent=True,
    ),
    ToolSpec(
        name="repo.summarise",
        capability="summarise the state of a repository",
        side_effects="none",
        level=Level.OBSERVE,
        inputs=("repo",),
        outputs=("summary",),
        idempotent=True,
    ),
    ToolSpec(
        name="web.research",
        capability="look something up and report what was found",
        side_effects="none, though what it reads is untrusted (AD-13)",
        level=Level.OBSERVE,
        inputs=("question",),
        outputs=("findings",),
    ),
    ToolSpec(
        name="files.write",
        capability="write a file inside a configured root",
        side_effects="creates or overwrites a local file",
        level=Level.SAFE,
        inputs=("path", "content"),
    ),
    ToolSpec(
        name="doc.generate",
        capability="produce a document from a template",
        side_effects="creates a local file",
        level=Level.SAFE,
        inputs=("template", "path"),
    ),
    ToolSpec(
        name="task.create",
        capability="capture a task against a project",
        side_effects="adds a row and an event, both reversible",
        level=Level.SAFE,
        inputs=("project", "title"),
        reads_untrusted_content=False,
    ),
    ToolSpec(
        name="repo.issue",
        capability="open an issue on a repository",
        side_effects="visible to anyone who can see the repository",
        level=Level.SAFE,
        inputs=("repo", "title", "body"),
    ),
    ToolSpec(
        name="repo.branch_and_commit",
        capability="commit work to a branch",
        side_effects="writes history to a branch; does not push",
        level=Level.SAFE,
        inputs=("repo", "branch", "message"),
    ),
    ToolSpec(
        name="message.send",
        capability="send a message to a person",
        side_effects="cannot be unsent once it has been read",
        level=Level.APPROVAL,
        inputs=("to", "text"),
    ),
    ToolSpec(
        name="repo.push",
        capability="push a branch to the remote",
        side_effects="publishes commits where others and CI will see them",
        level=Level.APPROVAL,
        inputs=("repo", "branch"),
    ),
    ToolSpec(
        name="repo.pull_request",
        capability="open a pull request",
        side_effects="notifies reviewers and starts CI",
        level=Level.APPROVAL,
        inputs=("repo", "branch", "title"),
    ),
    ToolSpec(
        name="content.publish",
        capability="publish content to a channel",
        side_effects="public, and a deletion is not an unpublish",
        level=Level.APPROVAL,
        inputs=("platform", "asset"),
    ),
    ToolSpec(
        name="browser.act",
        capability="drive a browser session",
        side_effects="whatever the page does; treated as outward-facing",
        level=Level.APPROVAL,
        inputs=("url", "script"),
    ),
    ToolSpec(
        name="shell.run",
        capability="run a command on this machine",
        side_effects="anything a command can do, including destroying data",
        level=Level.HIGH_RISK,
        inputs=("command",),
        enabled=False,
    ),
    ToolSpec(
        name="files.delete",
        capability="delete a file",
        side_effects="the file is gone unless a backup happens to hold it",
        level=Level.HIGH_RISK,
        inputs=("path",),
    ),
    ToolSpec(
        name="deploy.production",
        capability="deploy to production",
        side_effects="changes what live users are running",
        level=Level.HIGH_RISK,
        inputs=("service", "ref"),
    ),
)


def build_registry() -> Registry:
    registry = Registry()
    for spec in MVP_TOOLS:
        registry.register(spec)
    return registry
