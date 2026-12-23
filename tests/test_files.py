from datetime import date
from decimal import Decimal

import pytest

from expense_pipeline.files import InputError, read_claims, write_results
from expense_pipeline.models import ClaimResult

HEADER = "id,employee,submitted_date,amount_eur,description,document\n"


def test_reads_quoted_commas_and_local_letters(tmp_path):
    path = tmp_path / "claims.csv"
    path.write_text(HEADER + '19,Đorđe,2026-12-08,24.8,"Lunch, Muller GmbH",a.pdf\n', encoding="utf-8")

    [claim] = read_claims(path)

    assert (claim.employee, claim.description) == ("Đorđe", "Lunch, Muller GmbH")
    assert (claim.submitted_date, claim.amount_eur) == (date(2026, 12, 8), Decimal("24.8"))


def test_reports_the_line_that_is_not_valid(tmp_path):
    path = tmp_path / "claims.csv"
    path.write_text(HEADER + "1,Ana,2026-12-08,abc,x,a.pdf\n", encoding="utf-8")

    with pytest.raises(InputError, match="line 2, amount_eur"):
        read_claims(path)


def test_writes_the_required_format(tmp_path):
    path = tmp_path / "results.csv"
    write_results(path, [
        ClaimResult(id=1, category="meal", amount_eur="24.8", decision="MANUAL_REVIEW", reasoning='A "b", c.')
    ])

    assert path.read_text(encoding="utf-8") == (
        'id,category,amount_eur,decision,reasoning\n1,meal,24.80,MANUAL_REVIEW,"A ""b"", c."\n'
    )
