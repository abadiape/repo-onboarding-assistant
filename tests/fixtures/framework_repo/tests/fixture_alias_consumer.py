from fixture_examples import database as shared_database


def test_imported_fixture_alias(shared_database):
    assert shared_database
