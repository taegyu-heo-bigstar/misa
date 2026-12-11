"""Thread-safe bounded latest-first queue (drop oldest on overflow)."""
from collections import deque
from threading import Condition


class BoundedBuffer:
    def __init__(self, capacity):
        if capacity < 1:
            raise ValueError("capacity must be positive")
        self.capacity = capacity
        self._items = deque()
        self._condition = Condition()
        self.closed = False
        self.dropped = 0

    def push(self, item):
        with self._condition:
            if self.closed:
                return False
            if len(self._items) == self.capacity:
                self._items.popleft()
                self.dropped += 1
            self._items.append(item)
            self._condition.notify()
            return True

    def pop(self, timeout=None):
        with self._condition:
            self._condition.wait_for(lambda: self._items or self.closed, timeout)
            return self._items.popleft() if self._items else None

    def close(self, discard=False):
        with self._condition:
            self.closed = True
            if discard:
                self._items.clear()
            self._condition.notify_all()

    def __len__(self):
        with self._condition:
            return len(self._items)
