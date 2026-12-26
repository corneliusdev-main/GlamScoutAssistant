"""Keeps one visitor, or a busy day, from using up the AI budget.

The counts live in memory, so they start over when the server restarts. The
hard stop is the prepaid credit in the Claude Console, with auto-reload off.
"""

import threading
import time

PER_VISITOR_HOURLY = 10
EVERYONE_DAILY = 200
HOUR, DAY = 60 * 60, 24 * 60 * 60


class Limits:
    def __init__(self, per_visitor=PER_VISITOR_HOURLY, everyone=EVERYONE_DAILY, clock=time.monotonic):
        self.per_visitor, self.everyone, self.clock = per_visitor, everyone, clock
        self.asked = []   # (time, visitor) for the last day
        self.lock = threading.Lock()

    def allow(self, visitor):
        """Counts this question and returns True, or returns False when over a limit."""
        with self.lock:
            now = self.clock()
            self.asked = [(when, who) for when, who in self.asked if now - when < DAY]
            recent = sum(1 for when, who in self.asked if who == visitor and now - when < HOUR)
            if recent >= self.per_visitor or len(self.asked) >= self.everyone:
                return False
            self.asked.append((now, visitor))
            return True
