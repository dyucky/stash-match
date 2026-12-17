"""Temporary: proves the coverage check works. Not for merging."""


def describe(yards):
    if yards < 200:
        size = "small"
    elif yards < 800:
        size = "medium"
    else:
        size = "large"
    return f"{size} project"
