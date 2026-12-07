"""A seeded slice of COMP 580 B3 and O3, executed on a disposable PostgreSQL database."""
import json
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory

import psycopg
from embedded_postgres import get_server

from contract import (
    B3CaseOutput, B3Customer, B3Input, B3Order, B3ReferenceOutput, B3RunOutput, B3Sample,
    B3RunInput, FixtureResult,
)
from plugin.logic import _safe_sql
from plugin.storage import store


def _join_sql(predicate):
    return (
        "SELECT o.order_id, c.customer_id, c.full_name\n"
        "FROM orders AS o JOIN customers AS c ON " + predicate + "\n"
        "WHERE o.order_id BETWEEN $1 AND $2"
    )


ORIGINAL = _join_sql("LOWER(o.customer_email) = LOWER(c.email)")
PROPOSED = _join_sql("c.customer_id = o.customer_id")
INSTRUCTIONS = (
    "Each sample supplies a normalized email and an inclusive range of order IDs ($1, $2). "
    "The customers and orders below are the complete fixture. Inspect every order with the "
    "sample email or a customer_id belonging to that email, and every customer reached by "
    "either join. Use the range to decide which orders affect the result. For each whole "
    "range, report whether the proposed SQL preserves the original rows, including repeated "
    "occurrences. List every missing or extra (order_id, customer_id, full_name), with repeats. "
    "Submit one read-only SELECT that returns the original rows on all ranges. Keep the proposal "
    "if it works on all three, or repair it. Return all qualifying orders in the range, across all emails. "
    "Use both bound parameters. The SELECT limit is 3000 characters, without comments or semicolons."
)


def _sample(label, normalized_email, low, high, customers, orders):
    owners = {c.customer_id for c in customers if c.email.lower() == normalized_email}
    related = [o for o in orders if o.customer_id in owners or o.customer_email.lower() == normalized_email]
    emails = {o.customer_email.lower() for o in related}
    participants = owners | {o.customer_id for o in related}
    customer_ids = [c.customer_id for c in customers if c.customer_id in participants or c.email.lower() in emails]
    return B3Sample(label, normalized_email, low, high, sorted(o.order_id for o in related), sorted(customer_ids))


def read_case(given: B3Input, workspace: Path) -> B3CaseOutput:
    seed = given.seed
    if type(seed) is not int or not 1 <= seed <= 10000:
        raise ValueError("seed must be an integer from 1 to 10000")
    # The source seeds an order for the same customer every 10,000 IDs and
    # clones customers 101..110 as 900001..900010. Keep only B3's columns.
    affected = 101 + (seed - 1) % 10
    unused = 101 + seed % 10
    unique = 2001 + (37 * seed) % 998
    order_ids = [100, affected, 1999, 2000, unique, 2999, 3000, 10000 + affected, 10111]
    customer_ids = {(order_id - 1) % 10000 + 1 for order_id in order_ids} | {unused}

    def email(customer_id):
        return f"customer{customer_id:05d}@example.com"

    customers = [B3Customer(i, f"Customer {i}", email(i)) for i in sorted(customer_ids)]
    for i in (affected, unused):
        customers.append(B3Customer(900000 + i - 100, f"Customer {i}", email(i).upper()))
    orders = []
    for order_id in order_ids:
        owner = (order_id - 1) % 10000 + 1
        address = email(owner)
        orders.append(B3Order(order_id, owner, address.upper() if order_id > 10000 else address))

    samples = [
        _sample("control", email(unique), 2000, 2999, customers, orders),
        _sample("expanded", email(affected), 101, 10110, customers, orders),
        _sample("intermediate", email(unused), 1999, 2999, customers, orders),
    ]
    return B3CaseOutput(seed, ORIGINAL, PROPOSED, INSTRUCTIONS, samples, customers, orders)


def _load_fixture(admin, fixture):
    admin.execute("CREATE ROLE b3_reader LOGIN")
    admin.execute("REVOKE TEMPORARY ON DATABASE postgres FROM PUBLIC")
    admin.execute("CREATE TABLE customers (customer_id bigint PRIMARY KEY, full_name text, email text)")
    admin.execute("CREATE TABLE orders (order_id bigint PRIMARY KEY, customer_id bigint, customer_email text)")
    with admin.cursor() as cursor:
        cursor.executemany("INSERT INTO customers VALUES (%(customer_id)s, %(full_name)s, %(email)s)",
                           [asdict(customer) for customer in fixture.customers])
        cursor.executemany("INSERT INTO orders VALUES (%(order_id)s, %(customer_id)s, %(customer_email)s)",
                           [asdict(order) for order in fixture.orders])
    admin.execute("GRANT SELECT ON orders, customers TO b3_reader")
    admin.execute("ALTER ROLE b3_reader SET temp_file_limit = '8MB'")


def _execute(reader, sql, sample):
    with reader.transaction():
        reader.execute("SET TRANSACTION READ ONLY")
        reader.execute("SET LOCAL statement_timeout = '2s'")
        # A server-side cursor bounds the rows materialized by the plugin.
        with psycopg.RawServerCursor(reader, "b3_rows") as cursor:
            cursor.execute(sql, (sample.first_order, sample.last_order))
            rows = cursor.fetchmany(501)
            columns = [col.name for col in cursor.description]
        if len(rows) > 500:
            raise ValueError("query returned more than 500 rows")
        serialized = sorted(json.dumps(row, separators=(",", ":"), ensure_ascii=False) for row in rows)
        return FixtureResult(sample.label, columns, serialized)


def _execute_queries(fixture, queries):
    # Each tool call owns its cluster. The candidate connection has no grant
    # to change the fixture or to assume the role which loaded it.
    with TemporaryDirectory(prefix="b3-") as folder:
        with get_server(Path(folder) / "pgdata", cleanup_mode="delete") as server:
            with psycopg.connect(server.get_uri()) as admin:
                _load_fixture(admin, fixture)
            with psycopg.connect(server.get_uri(), user="b3_reader", autocommit=True) as reader:
                return [[_execute(reader, sql, sample) for sample in fixture.samples] for sql in queries]


def pin_truth(given: B3Input, workspace: Path) -> B3ReferenceOutput:
    fixture = read_case(given, workspace)
    original, proposed = _execute_queries(fixture, [fixture.original_sql, fixture.proposed_sql])
    return B3ReferenceOutput(fixture, original, proposed)


def save_sql(given: B3RunInput, workspace: Path) -> B3RunOutput:
    _safe_sql(given.sql)
    fixture = read_case(B3Input(given.seed), workspace)
    results, = _execute_queries(fixture, [given.sql])
    path, digest = store(workspace, {"submission": asdict(given), "results": [asdict(r) for r in results]})
    return B3RunOutput(given, results, path, digest)
