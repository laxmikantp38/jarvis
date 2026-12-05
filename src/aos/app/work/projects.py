"""The ventures the system starts out knowing about.

Seeded once and never overwritten, so anything the user edits stays edited.
"""

from __future__ import annotations

from aos.domain.work.project import Division, Project, ProjectStatus


def default_projects() -> list[Project]:
    return [
        Project(
            key="railzy",
            name="Railzy",
            objective="A live train product that has to become a business.",
            site="https://railzy.in",
            repo="railzy",
            summary="Railzy: a decision assistant for Indian train travel.",
            division=Division.BUSINESS,
        ),
        Project(
            key="ghumr",
            name="GHUMR",
            objective="Grow ghumr.in, the GHUMR store.",
            site="https://ghumr.in",
            repo="ghumr",
            brand="ghumr",
            summary="The GHUMR store. A separate business from GHUMR Bazaar.",
            division=Division.BUSINESS,
        ),
        Project(
            key="bazaar",
            name="GHUMR Bazaar",
            objective="Grow GHUMR Bazaar, the marketplace at bazaar.ghumr.in.",
            site="https://bazaar.ghumr.in",
            repo="bazaar",
            brand="bazaar",
            summary="GHUMR Bazaar. A separate business from GHUMR: own catalogue, brand and data.",
            division=Division.BUSINESS,
        ),
        Project(
            key="etu",
            name="Explore The Unmapped",
            objective="Grow the audience to the point it earns.",
            summary="His personal vlogging channel. Kept apart from every business.",
            division=Division.PERSONAL,
        ),
        Project(
            key="freelance",
            name="Freelance client",
            objective="Deliver the evening client work and keep the retainer.",
        ),
        Project(
            key="naxova",
            name="Naxova",
            objective="Form the parent company so contracting and invoicing become possible.",
            status=ProjectStatus.NOT_YET_FORMED,
        ),
        Project(
            key="personal",
            name="Personal",
            objective="Family, health, and everything that is not a venture.",
            summary="His personal day: routine, reminders and what he asks to be remembered.",
            division=Division.PERSONAL,
        ),
    ]


SUPERSEDED = {
    "ghumr": {
        "name": "Ghumr",
        "objective": "In development. Objective not yet described.",
    },
}
"""Values an earlier seed wrote; a row still holding one was never edited, so it is upgraded."""
