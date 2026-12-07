"""Check PostgreSQL execution receipts against an independent multiset join."""
import json
from collections import Counter
from dataclasses import asdict

from contract import Tool
from .checks import read_receipt, result, sql_ok


COLUMNS = ["order_id", "customer_id", "full_name"]


def _row(order_id, customer_id, full_name):
    return json.dumps([order_id, customer_id, full_name], ensure_ascii=False, separators=(",", ":"))


def _joins(fixture, sample):
    by_email = Counter()
    by_id = Counter()
    for order in fixture.orders:
        if sample.first_order <= order.order_id <= sample.last_order:
            for customer in fixture.customers:
                row = _row(order.order_id, customer.customer_id, customer.full_name)
                if order.customer_email.lower() == customer.email.lower():
                    by_email[row] += 1
                if order.customer_id == customer.customer_id:
                    by_id[row] += 1
    return by_email, by_id


def _matches(execution, label, rows):
    return execution.label == label and execution.columns == COLUMNS and Counter(execution.rows) == rows


def _reference_ok(reference, seed):
    fixture = reference.fixture
    if fixture.seed != seed or len(fixture.samples) != 3 or len({s.label for s in fixture.samples}) != 3:
        return False
    if len(reference.original) != len(fixture.samples) or len(reference.proposed) != len(fixture.samples):
        return False
    for sample, original, proposed in zip(fixture.samples, reference.original, reference.proposed):
        by_email, by_id = _joins(fixture, sample)
        if not _matches(original, sample.label, by_email) or not _matches(proposed, sample.label, by_id):
            return False
    return True


def _receipt_ok(output, workspace):
    record, error = read_receipt(workspace, output)
    if error:
        return result(False, error)
    expected = {"submission": asdict(output.submission), "results": [asdict(r) for r in output.results]}
    return result(record == expected, "PostgreSQL execution receipt checked")


def verify_input(tool, value):
    valid = type(value.seed) is int and 1 <= value.seed <= 10000
    if tool == Tool.B3_SAVE:
        valid = valid and sql_ok(value.sql)
    return result(valid, "B3 seed and input checked")


def verify_output(tool, input_value, output_value, workspace):
    if tool == Tool.B3_READ:
        ok = output_value.seed == input_value.seed and len(output_value.samples) == 3
        return result(ok, "seeded B3 samples provided")
    if tool == Tool.B3_PIN:
        return result(_reference_ok(output_value, input_value.seed), "pinned joins checked against fixture rows")
    if output_value.submission != input_value:
        return result(False, "saved query or assessment differs from submission")
    return _receipt_ok(output_value, workspace)


def _reported_rows(rows):
    return Counter(_row(r.order_id, r.customer_id, r.full_name) for r in rows)


def _differences(expected, actual):
    return {
        "missing_rows": [json.loads(row) for row in sorted((expected - actual).elements())],
        "extra_rows": [json.loads(row) for row in sorted((actual - expected).elements())],
    }


def verify_task(arguments, output, reference, workspace):
    submission = output.submission
    if reference is None or not _reference_ok(reference, arguments.seed):
        return result(False, "missing or inconsistent PostgreSQL reference")
    if submission.seed != arguments.seed or not verify_input(Tool.B3_SAVE, submission)["valid"]:
        return result(False, "invalid seed or submitted SQL")
    receipt = _receipt_ok(output, workspace)
    if not receipt["valid"]:
        return receipt

    samples = reference.fixture.samples
    assessments = {a.label: a for a in submission.assessments}
    if len(submission.assessments) != len(samples) or set(assessments) != {s.label for s in samples}:
        return result(False, "submit one assessment for every sample")
    if len(output.results) != len(samples):
        return result(False, "missing PostgreSQL executions")

    for original, proposed, actual in zip(reference.original, reference.proposed, output.results):
        label = original.label
        expected = Counter(original.rows)
        rewrite = Counter(proposed.rows)
        if actual.label != label or actual.columns != COLUMNS:
            return result(False, "query returned the wrong columns or sample", sample=label, columns=actual.columns)
        observed = Counter(actual.rows)
        if observed != expected:
            return result(False, "submitted SQL changes the original rows", sample=label,
                          **_differences(expected, observed))
        answer = assessments[label]
        if (answer.preserves_rows != (expected == rewrite)
                or _reported_rows(answer.missing_rows) != expected - rewrite
                or _reported_rows(answer.extra_rows) != rewrite - expected):
            return result(False, "assessment differs from the proposed join's actual row changes", sample=label,
                          **_differences(expected, rewrite))
    return result(True, "all three assessments and PostgreSQL row multisets match")
