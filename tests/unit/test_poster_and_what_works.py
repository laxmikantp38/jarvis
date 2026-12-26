"""The poster look renders in both tones, and the results loop never invents numbers."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

from PIL import Image

from aos.adapters.media.compositor import compose_on
from aos.adapters.media.poster import is_model_shot
from aos.app.marketing.insights import SocialInsights
from aos.app.marketing.results import PostResults, headline_pattern
from aos.app.marketing.what_works import report
from aos.domain.marketing.insight import SocialInsight
from aos.domain.marketing.publication import LIVE, TEST, Publication, PublicationStatus
from aos.ports.media import BrandKit, PostDesign, Product

KIT = BrandKit(
    key="ghumr",
    name="GHUMR",
    site="https://ghumr.in",
    primary="#851e20",
    secondary="#0a4446",
    background="#fffdf9",
    ink="#1a1a1a",
    tagline="Wear your journey",
    accent="#c9a45c",
)
START = datetime(2026, 12, 1, 10, tzinfo=UTC)


def _photo(path: Path, size: tuple[int, int]) -> Path:
    Image.new("RGB", size, (120, 40, 60)).save(path, "JPEG")
    return path


def test_poster_renders_light_and_dark_at_both_sizes(tmp_path: Path) -> None:
    photo = _photo(tmp_path / "model.jpg", (800, 1200))
    for tone, layout, size in (
        ("light", "square", (1080, 1080)),
        ("dark", "portrait", (1080, 1350)),
    ):
        design = PostDesign(
            "A very long headline that has to wrap and shrink to stay inside the column",
            "A subline.",
            layout=layout,
            style="poster",
            tone=tone,
            points=("Curated Ethnic Wear", "India's Craft Traditions", "Festive & Occasion Wear"),
        )
        made = compose_on(photo, design, KIT, tmp_path / f"{tone}.png")
        assert made.notes == ()
        with Image.open(made.path) as image:
            assert image.size == size


def test_a_small_or_square_photo_is_not_treated_as_a_model_shot(tmp_path: Path) -> None:
    assert is_model_shot(Image.new("RGB", (800, 1200), (90, 30, 40)))
    assert not is_model_shot(Image.new("RGB", (400, 600), (90, 30, 40)))
    assert not is_model_shot(Image.new("RGB", (1000, 1000), (90, 30, 40)))
    assert not is_model_shot(Image.new("RGB", (800, 1200), (255, 255, 255)))
    small = _photo(tmp_path / "small.jpg", (300, 300))
    design = PostDesign("Elegant / Anarkali", layout="square", style="poster")
    assert compose_on(small, design, KIT, tmp_path / "card.png").path.is_file()


class _Publications:
    """Just enough of the publication store: the published rows, newest first."""

    def __init__(self) -> None:
        self.rows: list[Publication] = []

    def recent(self, limit: int = 50) -> list[Publication]:
        return list(reversed(self.rows))[:limit]


class _Store:
    def __init__(self) -> None:
        self.rows: list[SocialInsight] = []

    def add(self, insight: SocialInsight) -> None:
        self.rows.append(insight)

    def for_publications(self, ids: list[str]) -> list[SocialInsight]:
        return [r for r in self.rows if r.publication_id in ids]


def _insights(
    clock: list[datetime], measure: object
) -> tuple[SocialInsights, _Publications, _Store]:
    rows, store = _Publications(), _Store()
    insights = SocialInsights(
        store=store,
        publications=rows,  # type: ignore[arg-type]
        brand_of=lambda asset_id: "ghumr",
        measure=measure,  # type: ignore[arg-type]
        now=lambda: clock[0],
    )
    return insights, rows, store


def _published(results: PostResults, count: int, rows: _Publications | None = None) -> None:
    for index in range(count):
        product = Product(
            f"https://ghumr.in/product/p{index}", f"Product {index}", category="Sarees"
        )
        style = "poster" if index % 2 else "editorial"
        design = PostDesign("Timeless / Sarees", layout="square", style=style, tone="dark")
        results.designed(f"a{index}", "ghumr", (product, design), START)
        results.published(f"a{index}", {"instagram": f"https://ig/{index}|ig{index}"}, START)
        if rows is not None:
            rows.rows.append(
                Publication(
                    f"p{index}",
                    f"a{index}",
                    "v1",
                    "instagram",
                    LIVE,
                    START,
                    START,
                    status=PublicationStatus.PUBLISHED,
                    platform_post_id=f"ig{index}",
                    published_at=START,
                )
            )


def test_numbers_are_read_once_when_due_and_never_without_an_account(tmp_path: Path) -> None:
    asked: list[str] = []

    def measure(brand: str, platform: str, post_id: str) -> dict[str, int] | None:
        asked.append(post_id)
        return {"reach": 100, "likes": 7, "saved": 2}

    clock = [START + timedelta(hours=47)]
    insights, rows, store = _insights(clock, measure)
    results = PostResults(tmp_path / "post-results.json", insights=insights)
    _published(results, 2, rows)
    assert results.refresh("ghumr") == 0
    clock[0] = START + timedelta(hours=49)
    assert results.refresh("ghumr") == 2
    clock[0] = START + timedelta(hours=50)
    assert results.refresh("ghumr") == 0, "asked once"
    clock[0] = START + timedelta(days=8)
    assert results.refresh("ghumr") == 2, "and at a week"
    assert asked == ["ig1", "ig0", "ig1", "ig0"]
    assert all(r.engagement == 9 for r in results.records("ghumr"))
    assert store.rows[0].metrics["comments"] is None, "a metric not given is null, not 0"
    assert store.rows[0].reason == "instagram did not give these for this post"

    later_clock = [START + timedelta(days=3)]
    later, later_rows, later_store = _insights(later_clock, lambda *_: None)
    other = PostResults(tmp_path / "other.json", insights=later)
    _published(other, 1, later_rows)
    assert other.refresh("ghumr") == 0
    assert later_store.rows == [], "no account: nothing asked, nothing stored"
    assert not other.records()[0].measured


def test_unavailable_numbers_are_null_with_the_reason_and_test_posts_are_never_measured(
    tmp_path: Path,
) -> None:
    clock = [START + timedelta(days=3)]
    asked: list[str] = []

    def measure(brand: str, platform: str, post_id: str) -> dict[str, int]:
        asked.append(post_id)
        return {}

    insights, rows, store = _insights(clock, measure)
    insights = replace(insights, lacking=lambda brand, platform: "instagram_manage_insights")
    results = PostResults(tmp_path / "post-results.json", insights=insights)
    _published(results, 1, rows)
    rows.rows.append(replace(rows.rows[0], id="t0", asset_id="t0", mode=TEST))
    assert results.refresh("ghumr") == 1
    assert asked == ["ig0"], "the test post is never sent to the platform"
    (reading,) = store.rows
    assert set(reading.metrics.values()) == {None}
    assert reading.reason == "token lacks instagram_manage_insights"
    assert not results.records()[0].measured


def test_the_report_waits_for_five_measured_posts_then_names_a_winner(tmp_path: Path) -> None:
    likes = iter(range(10, 70, 10))
    clock = [START + timedelta(days=3)]
    insights, rows, _ = _insights(clock, lambda *_: {"likes": next(likes)})
    results = PostResults(tmp_path / "post-results.json", insights=insights)
    _published(results, 6, rows)
    rows.rows.reverse()  # measured oldest first, so a0 has 10 likes and a5 has 60
    early = report(results.records("ghumr"))
    assert "Not enough measured posts yet (0 of 5)" in early
    assert "engagement" not in early
    results.refresh("ghumr")
    reuse = report(results.records("ghumr"), roll=lambda: 0.1)
    assert "Winning pattern: style poster, tone dark" in reuse
    assert "REUSE" in reuse
    assert "engagement 60" in reuse
    assert "TRY A VARIANT - style poster, tone light" in report(
        results.records("ghumr"), roll=lambda: 0.9
    )


def test_headline_patterns() -> None:
    assert headline_pattern("Elegant / Anarkali") == "adjective + garment"
    assert headline_pattern("Made for the moment") == "longer mood line"
    assert headline_pattern("Ready for Diwali?") == "question"
