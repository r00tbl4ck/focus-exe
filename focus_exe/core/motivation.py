"""Daily motivational messages (original texts), one per calendar day."""

from __future__ import annotations

import hashlib
from datetime import date

MESSAGES: tuple[str, ...] = (
    "Small, focused steps add up to remarkable progress.",
    "One session at a time. That is all today asks of you.",
    "Clarity comes from doing, not from waiting to feel ready.",
    "Protect your attention - it is the most valuable thing you spend.",
    "Start before you feel like it. Momentum will meet you halfway.",
    "Progress beats perfection. Ship the next small piece.",
    "Twenty-five minutes of real focus outweighs hours of distraction.",
    "Your future self is built from what you do in the next session.",
    "Close the extra tabs. Open the one thing that matters.",
    "Rest is part of the work. Take your breaks seriously.",
    "Consistency is a quiet superpower. Show up again today.",
    "Begin with the hardest task while your mind is fresh.",
    "A clear goal turns busy time into productive time.",
    "Done is a habit. Practise it with every finished session.",
    "You do not need more time, just fewer interruptions.",
    "Deep work is rare - which is exactly why it is valuable.",
    "Make today's goal small enough to start and big enough to matter.",
    "Every expert was once a beginner who kept practising.",
    "Focus is a muscle. Every session makes it a little stronger.",
    "Write down the distraction, then return to the task.",
    "The best plan is the one you actually start.",
    "Energy follows attention. Point it somewhere worthwhile.",
    "Break big projects into sessions, and sessions into wins.",
    "Discipline today buys freedom tomorrow.",
    "Notice the urge to switch tasks - and let it pass.",
    "A short walk between sessions can unlock a stuck idea.",
    "Measure your day by focus, not by busyness.",
    "Finish what you started before starting something new.",
    "Quiet the noise. Your best work lives in the silence.",
    "Today is a fresh streak waiting to grow.",
    "Effort compounds. Keep stacking focused minutes.",
    "The timer is ticking for you, not against you.",
    "You are closer than you think. One more session.",
    "Choose one priority. Give it your full attention.",
    "Great work is mostly patient, ordinary effort repeated.",
    "Breathe, settle in, and press start.",
    "Your attention is a vote for what matters to you.",
    "A tidy desk and a single task make a calm mind.",
    "Turn 'someday' into a scheduled focus session.",
    "Celebrate the small wins - they power the big ones.",
)


def message_for(day: date | None = None) -> str:
    day = day or date.today()
    digest = hashlib.sha256(day.isoformat().encode()).digest()
    return MESSAGES[int.from_bytes(digest[:4], "big") % len(MESSAGES)]
