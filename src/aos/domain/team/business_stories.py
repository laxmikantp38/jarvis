"""Real stories of big businesses that began small, for the personal assistant to tell him.

Every fact here was checked against published sources on 2026-12-30; where they disagree the
detail is left out or said loosely. She tells the story in her own words, but the facts, names,
dates and figures are these and no others.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class RealStory:
    title: str
    facts: str
    idea: str

    def told(self) -> str:
        return f"{self.title}. True facts: {self.facts} The idea to keep: {self.idea}"


REAL = (
    RealStory(
        "Dhirubhai Ambani and Reliance",
        "He went to Aden as a teenager to work for a Shell distributor and served at a petrol "
        "pump. Back in Mumbai he began trading spices as Reliance Commercial Corporation from a "
        "room of 350 square feet with one table, three chairs and a telephone. Later came a "
        "textile mill at Naroda and the Vimal brand, named after his brother's son. In 1977 "
        "Reliance went public and about 58,000 people invested, many from small towns.",
        "a small room is enough to begin; trust brings the rest.",
    ),
    RealStory(
        "Falguni Nayar and Nykaa",
        "She was an investment banker at Kotak for about 18 years and a managing director there. "
        "In 2012, close to fifty, she left and started an online beauty shop with her own "
        "money. In November 2021 Nykaa was listed on the stock exchange and she became India's "
        "wealthiest self-made woman.",
        "it is not late; what you learned before is your capital.",
    ),
    RealStory(
        "Karsanbhai Patel and Nirma",
        "In 1969 he was a chemist in a Gujarat government department. He made a washing powder "
        "in his backyard in Ahmedabad and sold it door to door from his bicycle, on the way to "
        "work, at a small part of the price of the big brands. He named it after his daughter "
        "Nirupama. After about three years he left his job, and within some ten years "
        "Nirma was among the largest selling detergents in India.",
        "serve the customers the big brands forgot.",
    ),
    RealStory(
        "Ratan Tata, the Indica and Jaguar Land Rover",
        "The Indica car came in 1998 and sold badly at first. In 1999 he and his team flew to "
        "Detroit to offer the car business to Ford. By the account of one who was there the "
        "meeting was humiliating, and they came home without selling. He kept the business and "
        "worked on it. In 2008 Tata Motors bought Jaguar and Land Rover from Ford for about 2.3 "
        "billion dollars.",
        "answer an insult with work, not with words.",
    ),
    RealStory(
        "Verghese Kurien and Amul",
        "Milk farmers of Kaira in Gujarat were paid badly by a buyer who had the monopoly. In "
        "1946 they formed their own cooperative under Tribhuvandas Patel. Kurien, a "
        "young engineer, came to Anand around 1949 and stayed. The brand became Amul. From 1970 "
        "Operation Flood took the model across the country, and India became the world's leading "
        "milk producer.",
        "small people together are bigger than a giant.",
    ),
    RealStory(
        "Kalpana Saroj and Kamani Tubes",
        "She was born in a village near Akola in 1961, was married at twelve and treated "
        "cruelly, and left. She worked in a garment factory in Mumbai for a few rupees and built "
        "a business of her own. Later she took over Kamani Tubes, a company drowning in debt, "
        "talked the lenders into reducing the penalties, and brought it back to profit. In 2013 "
        "she received the Padma Shri.",
        "where you start does not decide where you end.",
    ),
    RealStory(
        "James Dyson and the vacuum cleaner",
        "He wanted a vacuum cleaner without a bag. He built 5,127 prototypes over about five "
        "years; 5,126 of them failed. He was deep in debt, and it was 1993 before a cleaner under "
        "his own name, the DC01, came out.",
        "each failure is one answer less to look for.",
    ),
    RealStory(
        "The founders of Airbnb",
        "In 2008 investors kept turning them down and their credit cards were full. They sold "
        "boxes of cereal with the presidential candidates on them, Obama O's and Cap'n McCain's, "
        "at 40 dollars each, and made about 30,000 dollars. Paul Graham of Y Combinator doubted "
        "the idea, but the cereal showed him people who do not give up, and he took them in.",
        "when no money comes, find a clever way to last one month more.",
    ),
    RealStory(
        "Sara Blakely and Spanx",
        "She sold fax machines door to door for seven years. With 5,000 dollars of savings and no "
        "investor she made a new kind of shapewear. She sent it to Oprah Winfrey with a "
        "handwritten note, and Oprah praised it on her show. In 2012 Forbes named her the "
        "youngest self-made woman billionaire.",
        "hearing no every day is training, not defeat.",
    ),
    RealStory(
        "How LEGO came back",
        "Around 2004 LEGO was close to bankruptcy: it had spread into too many things. Jorgen Vig "
        "Knudstorp became its chief, the first from outside the family. He watched the cash, sold "
        "most of the theme parks, cut the number of different parts and went back to the brick. "
        "LEGO grew into one of the biggest toy companies in the world.",
        "when it is hard, do fewer things and do them better.",
    ),
)


_STORY = re.compile(r"\b(stor(y|ies)|kaha+ni(ya+n?)?)\b|कहानी|कहानियाँ", re.IGNORECASE)
_BUSINESS = re.compile(
    r"\b(business|motivat\w*|inspir\w*|founders?|compan(y|ies)|startups?|entrepreneurs?|success)\b"
    r"|बिज़नेस|बिजनेस|मोटिवेश",
    re.IGNORECASE,
)
_ANOTHER = re.compile(
    r"^\W*(please |ok(ay)? |yes,? )?(tell me )?(another|one more|next|ek aur|aur ek|एक और)\b"
    r"(\s+(one|story|kahani|कहानी|please|sunao))*\W*$",
    re.IGNORECASE,
)
SHORTEST_NAME = 4
"""Shorter words in a title ("The", "How") name nobody."""


def real_story(turn: int) -> RealStory:
    return REAL[turn % len(REAL)]


def wanted(text: str, *, before: bool) -> bool:
    """Whether he asks for a real one; `before`: his last request was one, so "another" is too."""
    if _STORY.search(text) and _BUSINESS.search(text):
        return True
    return before and bool(_ANOTHER.match(text))


def named(text: str) -> RealStory | None:
    """The story of somebody he names, when it is one of these."""
    said = set(re.findall(r"\w+", text.lower()))
    for story in REAL:
        names = re.findall(r"\w+", story.title)
        if any(n[0].isupper() and len(n) >= SHORTEST_NAME and n.lower() in said for n in names):
            return story
    return None


def beside(story: RealStory) -> str:
    """The checked facts, put beside his request: far away in her brief they were passed over."""
    return (
        "(For you, not from him. Tell him exactly this true story, as a story of 150 to 300 "
        "words. The first character is \U0001f4d6, then a title; no line before it. Name the "
        "people and the company as given here. Only these facts: add no number, date, place or "
        "quote, use no tool, mention no reminder. Only if he named another company or "
        f"person, tell that one instead, with nothing you are not sure of. {story.told()})"
    )
