"""Typed SQL repair contract: a query is tested against several pinned datasets."""
from dataclasses import dataclass
from enum import Enum
from typing import Annotated
from slimconfig import Output

class Tool(Enum):
    PIN = "pin_sql_truth"
    READ = "read_sql_case"
    SAVE = "run_candidate_sql"
    B3_READ = "read_b3_case"
    B3_PIN = "pin_b3_truth"
    B3_SAVE = "run_b3_sql"

class Task(Enum):
    MAIN = "repair-sql"
    B3 = "repair-b3-join"

@dataclass
class CaseInput(Output):
    case: Annotated[str, "Query case: region-revenue or overdue-count"]
    seed: Annotated[int, "Deterministic integer fixture seed, 1 through 10000"]

@dataclass
class Customer(Output):
    customer_id: int
    region: str

@dataclass
class Order(Output):
    order_id: int
    customer_id: int
    status: str
    due_date: str

@dataclass
class Payment(Output):
    payment_id: int
    order_id: int
    amount_cents: int

@dataclass
class Fixture(Output):
    label: str
    customers: list[Customer]
    orders: list[Order]
    payments: list[Payment]

@dataclass
class FixtureResult(Output):
    label: str
    columns: list[str]
    rows: Annotated[list[str], "Sorted JSON strings representing each row in column order; duplicates retained"]

@dataclass
class ReadOutput(Output):
    case: str
    seed: int
    schema: str
    requirement: str
    broken_query: str
    rules: str

@dataclass
class ReferenceOutput(Output):
    case: str
    seed: int
    fixtures: list[Fixture]
    expected: list[FixtureResult]

@dataclass
class RunInput(Output):
    case: str
    seed: int
    sql: Annotated[str, "Read-only SELECT statement that satisfies the requirement on every fixture"]

@dataclass
class RunOutput(Output):
    case: str
    seed: int
    sql: str
    path: str
    digest: str
    results: list[FixtureResult]

@dataclass
class B3Input(Output):
    seed: Annotated[int, "Fixture seed from 1 through 10000"]

@dataclass
class B3Customer(Output):
    customer_id: int
    full_name: str
    email: str

@dataclass
class B3Order(Output):
    order_id: int
    customer_id: int
    customer_email: str

@dataclass
class B3Sample(Output):
    label: str
    normalized_email: str
    first_order: int
    last_order: int
    order_ids: Annotated[list[int], "Every order associated with the sampled email by either join, before range filtering"]
    customer_ids: Annotated[list[int], "Every customer with this email or reached by either join from these orders"]

@dataclass
class B3CaseOutput(Output):
    seed: int
    original_sql: str
    proposed_sql: str
    instructions: str
    samples: list[B3Sample]
    customers: list[B3Customer]
    orders: list[B3Order]

@dataclass
class B3Row(Output):
    order_id: int
    customer_id: int
    full_name: str

@dataclass
class B3Assessment(Output):
    label: str
    preserves_rows: bool
    missing_rows: Annotated[list[B3Row], "Rows the proposed ID join loses, one entry per lost occurrence"]
    extra_rows: Annotated[list[B3Row], "Rows the proposed ID join adds, one entry per extra occurrence"]

@dataclass
class B3ReferenceOutput(Output):
    fixture: B3CaseOutput
    original: list[FixtureResult]
    proposed: list[FixtureResult]

@dataclass
class B3RunInput(Output):
    seed: int
    sql: Annotated[str, "One read-only PostgreSQL SELECT for all samples, using $1 and $2 for inclusive order bounds"]
    assessments: Annotated[list[B3Assessment], "Assess the proposed rewrite for each labeled order range"]

@dataclass
class B3RunOutput(Output):
    submission: B3RunInput
    results: list[FixtureResult]
    path: str
    digest: str

TOOLS = {
    Tool.PIN: (CaseInput, ReferenceOutput),
    Tool.READ: (CaseInput, ReadOutput),
    Tool.SAVE: (RunInput, RunOutput),
    Tool.B3_READ: (B3Input, B3CaseOutput),
    Tool.B3_PIN: (B3Input, B3ReferenceOutput),
    Tool.B3_SAVE: (B3RunInput, B3RunOutput),
}
TASKS = {Task.MAIN: (CaseInput, RunOutput), Task.B3: (B3Input, B3RunOutput)}
