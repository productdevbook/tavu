import sys


def total(n):
    return sum(list(i * 3 + 1 for i in range(n)))


print(total(int(sys.argv[1])))
