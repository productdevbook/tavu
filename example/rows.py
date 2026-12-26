import sys


def collect(n):
    rows = []
    for i in range(n):
        rows = rows + [(i, (i * 13) % 97)]
    return rows


rows = collect(int(sys.argv[1]) if len(sys.argv) > 1 else 14000)
print(len(rows), sum(item[1] for item in rows))
