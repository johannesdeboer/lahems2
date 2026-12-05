"""Read stepwise Recorder series with unavailable periods."""

from bisect import bisect_right


class RecordedSeries:
    """Piecewise constant Recorder values with explicit unknown periods."""

    def __init__(self, states, convert):
        self.times = [state.last_updated for state in states]
        self.values = [convert(state) for state in states]

    def at(self, time):
        index = bisect_right(self.times, time) - 1
        if index >= 0:
            return self.values[index]
        return None

    def average(self, start, end):
        value = self.at(start)
        total = 0.0
        cursor = start
        first, last = bisect_right(self.times, start), bisect_right(self.times, end)
        for index in range(first, last):
            time = self.times[index]
            if time == end:
                break
            if value is None:
                return None
            total += (time - cursor).total_seconds() * value
            cursor, value = time, self.values[index]
        if value is None:
            return None
        return (total + (end - cursor).total_seconds() * value) / (end - start).total_seconds()
