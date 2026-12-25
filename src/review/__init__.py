"""The billing review: checks that read a month of plain exports.

The reader (`reader_csv`) is the only part that knows the export layout. The
checks read the model in `model` and nothing else. These checks are not dbt
tests and `run_all.py` does not run them, so the 24-month audit is unchanged.
"""
