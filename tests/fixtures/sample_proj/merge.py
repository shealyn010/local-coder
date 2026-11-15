def merge_intervals(intervals):
    """Merge overlapping or touching [start, end] intervals.

    Input may be unsorted. Returns a new sorted list of merged intervals.
    Must not mutate the input list or its inner lists.
    """
    result = []
    for start, end in intervals:
        if result and start < result[-1][1]:
            result[-1][1] = max(result[-1][1], end)
        else:
            result.append([start, end])
    return result
