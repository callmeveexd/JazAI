"""Common requests answered at once by fixed rules, without the AI model: questions about JazAI, sums and units,
shopping and to-do lists, dates, coins and dice. Each skill_*.py returns None for anything it is not sure about."""
from __future__ import annotations

from app.core import skill_app, skill_daily, skill_math

SKILLS = (skill_app, skill_math, skill_daily)


def list_answer(text: str, name: str = "JazAI"):
    """A shopping or to-do list request, or None. The window asks this before reminders, calendar and website rules,
    so that the words of a list item ("reminder cards", "look at example.com") do not set those off."""
    cleaned = skill_daily._clean(text, name)
    patterns = (skill_daily._CLEAR, skill_daily._SHOW, skill_daily._REMOVE) + skill_daily._ADD
    if not any(pattern.fullmatch(cleaned) for pattern in patterns):
        return None
    return skill_daily.answer(text, name)


def answer(text: str, name: str = "JazAI"):
    for skill in SKILLS:
        reply = skill.answer(text, name)
        if reply is not None:
            return reply
    return None
