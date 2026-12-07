from collections import Counter
from copy import deepcopy

import psycopg
import pytest

from contract import B3Assessment, B3Customer, B3Input, B3Order, B3Row, B3RunInput
from plugin import b3
from verifier import verify_input, verify_output, verify_task


TASK = B3Input(7)


def assessments():
    # Orders 107 and 10107 both reference 107, whose email also belongs to 900007.
    return [
        B3Assessment("control", True, [], []),
        B3Assessment("expanded", False, [
            B3Row(107, 900007, "Customer 107"),
            B3Row(10107, 900007, "Customer 107"),
        ], []),
        B3Assessment("intermediate", True, [], []),
    ]


@pytest.fixture(scope="module")
def pinned(tmp_path_factory):
    workspace = tmp_path_factory.mktemp("b3")
    reference = b3.pin_truth(TASK, workspace)
    assert verify_output("pin_b3_truth", TASK, reference, workspace)["valid"]
    return reference


@pytest.mark.parametrize("seed", [1, 7, 10, 10000])
def test_sample_exposes_all_join_participants(seed, tmp_path):
    given = B3Input(seed)
    fixture = b3.read_case(given, tmp_path)
    assert verify_output("read_b3_case", given, fixture, tmp_path)["valid"]
    control, expanded, intermediate = fixture.samples
    assert (control.first_order, control.last_order) == (2000, 2999)
    for sample, counts in [(control, (1, 1)), (expanded, (2, 2)), (intermediate, (2, 0))]:
        customers = [c for c in fixture.customers if c.email.lower() == sample.normalized_email]
        by_id = {c.customer_id for c in customers}
        orders = [o for o in fixture.orders
                  if o.customer_email.lower() == sample.normalized_email or o.customer_id in by_id]
        assert (len(customers), len(orders)) == counts
        assert sample.customer_ids == sorted(by_id)
        assert sample.order_ids == sorted(o.order_id for o in orders)
        assert all(sample.first_order <= o.order_id <= sample.last_order for o in orders)
    assert b3.read_case(given, tmp_path) == fixture


def test_rewrite_exposes_exact_missing_rows(tmp_path, pinned):
    originals = [Counter(r.rows) for r in pinned.original]
    proposed = [Counter(r.rows) for r in pinned.proposed]
    assert originals[0] == proposed[0] and sum(originals[0].values()) == 3
    assert originals[2] == proposed[2] and sum(originals[2].values()) == 4
    assert sum(originals[1].values()) == 9 and sum(proposed[1].values()) == 7

    given = B3RunInput(TASK.seed, pinned.fixture.proposed_sql, assessments())
    output = b3.save_sql(given, tmp_path)
    verdict = verify_task("repair-b3-join", TASK, output, pinned, tmp_path)
    assert not verdict["valid"]
    assert sorted(verdict["details"]["missing_rows"]) == [
        [107, 900007, "Customer 107"], [10107, 900007, "Customer 107"]
    ]
    assert verdict["details"]["extra_rows"] == []

def test_inspection_includes_participants_reached_through_either_key():
    customers = [
        B3Customer(1, "A", "a@example.com"), B3Customer(2, "B", "b@example.com"),
        B3Customer(3, "C", "c@example.com"), B3Customer(4, "D", "d@example.com"),
    ]
    orders = [B3Order(10, 1, "b@example.com"), B3Order(20, 3, "A@example.com"), B3Order(30, 4, "d@example.com")]
    sample = b3._sample("sample", "a@example.com", 10, 19, customers, orders)
    assert sample.order_ids == [10, 20]
    assert sample.customer_ids == [1, 2, 3]


def test_equal_counts_with_wrong_customer_id_fail(tmp_path, pinned):
    sql = b3.ORIGINAL.replace("c.customer_id,", "o.customer_id AS customer_id,")
    output = b3.save_sql(B3RunInput(TASK.seed, sql, assessments()), tmp_path)
    assert [len(r.rows) for r in output.results] == [len(r.rows) for r in pinned.original]
    verdict = verify_task("repair-b3-join", TASK, output, pinned, tmp_path)
    assert not verdict["valid"] and verdict["details"]["sample"] == "expanded"
    assert sorted(verdict["details"]["extra_rows"]) == [
        [107, 107, "Customer 107"], [10107, 107, "Customer 107"],
    ]


def test_equivalent_postgres_repair_and_receipt(tmp_path, pinned):
    sql = pinned.fixture.original_sql.replace("LOWER(", "UPPER(").replace("o.order_id,", "o.order_id::bigint,")
    given = B3RunInput(TASK.seed, sql, list(reversed(assessments())))
    assert verify_input("run_b3_sql", given)["valid"]
    output = b3.save_sql(given, tmp_path)
    assert verify_output("run_b3_sql", given, output, tmp_path)["valid"]
    assert verify_task("repair-b3-join", TASK, output, pinned, tmp_path)["valid"]
    output.results[0].rows.pop()
    assert not verify_task("repair-b3-join", TASK, output, pinned, tmp_path)["valid"]
    assert not verify_output("run_b3_sql", given, output, tmp_path)["valid"]


def test_one_extra_copy_of_each_row_fails_even_when_row_sets_match(tmp_path, pinned):
    sql = pinned.fixture.original_sql.replace("WHERE", "CROSS JOIN (VALUES (1), (2)) copies(n) WHERE")
    output = b3.save_sql(B3RunInput(TASK.seed, sql, assessments()), tmp_path)
    assert set(output.results[0].rows) == set(pinned.original[0].rows)
    verdict = verify_task("repair-b3-join", TASK, output, pinned, tmp_path)
    assert not verdict["valid"]
    assert verdict["details"]["missing_rows"] == []
    assert len(verdict["details"]["extra_rows"]) == len(pinned.original[0].rows)


def test_duplicate_alone_and_inexact_witnesses_fail_with_correct_sql(tmp_path, pinned):
    wrong_answers = assessments()
    wrong_answers[2].preserves_rows = False
    saved = b3.save_sql(B3RunInput(TASK.seed, b3.ORIGINAL, wrong_answers), tmp_path)
    assert saved.results == pinned.original
    verdict = verify_task("repair-b3-join", TASK, saved, pinned, tmp_path)
    assert not verdict["valid"] and verdict["details"]["sample"] == "intermediate"

    wrong_witnesses = assessments()
    wrong_witnesses[1].missing_rows[1] = wrong_witnesses[1].missing_rows[0]
    saved = b3.save_sql(B3RunInput(TASK.seed, b3.ORIGINAL, wrong_witnesses), tmp_path)
    verdict = verify_task("repair-b3-join", TASK, saved, pinned, tmp_path)
    assert not verdict["valid"] and verdict["details"]["sample"] == "expanded"


def test_inconsistent_reference_and_out_of_range_seed(tmp_path, pinned):
    changed = deepcopy(pinned)
    changed.original[0].rows *= 2
    assert not verify_output("pin_b3_truth", TASK, changed, tmp_path)["valid"]
    assert not verify_input("read_b3_case", B3Input(0))["valid"]
    with pytest.raises(ValueError, match="seed"):
        b3.read_case(B3Input(10001), tmp_path)


def test_b3_accepts_only_read_only_submissions(tmp_path):
    bad = B3RunInput(7, "DELETE FROM orders", assessments())
    assert not verify_input("run_b3_sql", bad)["valid"]
    with pytest.raises(ValueError, match="SELECT"):
        b3.save_sql(bad, tmp_path)
    # This is a SELECT and passes the text check. PostgreSQL enforces read-only access.
    lock = B3RunInput(7, b3.ORIGINAL + " FOR UPDATE", assessments())
    with pytest.raises((psycopg.errors.ReadOnlySqlTransaction, psycopg.errors.InsufficientPrivilege)):
        b3.save_sql(lock, tmp_path)
    assert not (tmp_path / "reports").exists()
