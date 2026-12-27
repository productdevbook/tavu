import sys


def total(start, stop, step):
    return sum([i * 3 + 1 for i in range(start, stop, step)])


print(total(*map(int, sys.argv[1:])))
