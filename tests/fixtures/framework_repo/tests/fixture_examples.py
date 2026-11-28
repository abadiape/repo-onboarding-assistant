import pytest


@pytest.fixture
def database():
    return object()


@pytest.fixture(name="renamed_database")
def alternate_database():
    return object()


@pytest.fixture
def repository(database):
    return database


def test_repository(repository, unknown_fixture):
    assert repository


def test_alias_fixture(renamed_database):
    assert renamed_database


@pytest.mark.parametrize("value", [1, 2])
def test_parameterized(value):
    assert value


def ordinary_function(database):
    return database
