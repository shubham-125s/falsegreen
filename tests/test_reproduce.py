from falsegreen.eval import reproduce


def test_the_dev_and_test_tables_rebuild_from_committed_predictions() -> None:
    reproduce.main()  # raises SystemExit on any table line that differs
