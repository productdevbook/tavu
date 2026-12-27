import sys

project, size, offset = sys.argv[1:]
n = int(size)
start = int(offset)


def indices(count):
    return range(start, start + n * count)


if project == "markupsafe":
    from markupsafe import Markup

    template = Markup("<li>{}: {}</li>")
    for i in indices(20000):
        print(template.format(i, f"Tea & <coffee> {i % 50}"))
elif project == "itsdangerous":
    from itsdangerous import URLSafeSerializer

    serializer = URLSafeSerializer("example")
    for i in indices(4000):
        print(serializer.dumps({"user": i, "roles": ["editor", "reader"]}))
elif project == "jinja":
    from jinja2 import Environment

    render = (
        Environment(autoescape=True)
        .from_string("{% for r in rows %}<li>{{ r.name|upper }} & {{ r.price }}</li>{% endfor %}")
        .render
    )
    print(render(rows=[dict(name=f"Book & {i}", price=i % 50) for i in indices(40000)]))
elif project == "attrs":
    import attrs

    @attrs.define
    class Item:
        name: str
        price: int
        tags: list

    for i in indices(20000):
        print(attrs.asdict(Item(f"Book {i}", i % 50, ["new", "sale"])))
elif project == "jmespath.py":
    import jmespath

    query = jmespath.compile("[?price >= `25`].{title: name, cost: price}")
    print(query.search([dict(name=f"Book {i}", price=i % 50) for i in indices(40000)]))
elif project == "tinydb":
    from tinydb import Query, TinyDB
    from tinydb.storages import MemoryStorage

    db = TinyDB(storage=MemoryStorage)
    db.insert_multiple(dict(name=f"Book {i}", price=i % 50) for i in indices(6000))
    for value in range(25):
        print(db.search(Query().price == value))
elif project == "h11":
    import h11

    for i in indices(3000):
        conn = h11.Connection(h11.SERVER)
        conn.receive_data(f"GET /{i} HTTP/1.1\r\nHost: shop.test\r\nAccept: */*\r\n\r\n".encode())
        print(conn.next_event(), conn.next_event())
elif project == "parso":
    import parso

    tree = parso.parse("".join(f"price_{i} = total[{i}] * 1.2\n" for i in indices(1500)))
    print(tree.get_code())
else:
    raise ValueError(project)
