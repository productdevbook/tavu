import sys


def total(n):
    return sum([(i * 13) % 97 for i in range(n)])


print(total(int(sys.argv[1])))
