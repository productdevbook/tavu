import sys


def total(start, stop, step):
    return sum(list(range(start, stop, step)))


print(total(*map(int, sys.argv[1:])))
