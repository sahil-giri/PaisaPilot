"""The guard that stops integration tests from wiping the main database.

Uses made-up hostnames and credentials only; nothing here connects to a database.
"""

import pytest

from tests.conftest import database_identity, same_database

MAIN_POOLED = "postgresql://owner:pw@ep-main-123-pooler.ap-southeast-1.aws.neon.tech/paisapilot"
MAIN_DIRECT = "postgresql://owner:pw@ep-main-123.ap-southeast-1.aws.neon.tech/paisapilot"
TEST_BRANCH = "postgresql://owner:pw@ep-test-456.ap-southeast-1.aws.neon.tech/paisapilot"


@pytest.mark.parametrize(
    "variant",
    [
        MAIN_POOLED,
        MAIN_DIRECT,
        MAIN_DIRECT.replace("ep-main-123", "EP-MAIN-123"),  # case differs
        MAIN_DIRECT.replace(".neon.tech/", ".neon.tech./"),  # trailing dot
        MAIN_DIRECT.replace(".neon.tech/", ".neon.tech:5432/"),  # explicit default port
        MAIN_DIRECT + "?sslmode=require&channel_binding=require",  # different options
        MAIN_DIRECT.replace("owner:pw", "other_user:other_pw"),  # different credentials
        MAIN_DIRECT.replace("postgresql://", "postgres://"),  # scheme alias
        MAIN_DIRECT.replace("postgresql://", "postgresql+psycopg://"),  # explicit driver
    ],
)
def test_every_spelling_of_main_is_refused(variant):
    assert same_database(variant, MAIN_POOLED)
    assert same_database(variant, MAIN_DIRECT)


def test_pooled_and_direct_main_are_the_same_database():
    assert database_identity(MAIN_POOLED) == database_identity(MAIN_DIRECT)
    assert database_identity(MAIN_POOLED) == (
        "ep-main-123.ap-southeast-1.aws.neon.tech",
        5432,
        "paisapilot",
    )


def test_separate_branch_is_allowed():
    assert not same_database(TEST_BRANCH, MAIN_POOLED)
    assert not same_database(TEST_BRANCH, MAIN_DIRECT)
    assert not same_database(TEST_BRANCH.replace("ep-test-456", "ep-test-456-pooler"), MAIN_DIRECT)


def test_same_server_different_database_is_allowed():
    other_db = MAIN_DIRECT.replace("/paisapilot", "/paisapilot_test")
    assert not same_database(other_db, MAIN_DIRECT)


def test_different_port_is_a_different_server():
    assert not same_database(
        "postgresql://u:p@localhost:5433/db", "postgresql://u:p@localhost:5432/db"
    )


def test_pooler_only_stripped_from_endpoint_label():
    # "-pooler" elsewhere in the hostname must not be removed.
    a = "postgresql://u:p@ep-x.my-pooler.example.com/db"
    assert database_identity(a)[0] == "ep-x.my-pooler.example.com"


@pytest.mark.parametrize("bad", ["not a url", "postgresql://u:p@host:notaport/db", ""])
def test_unparseable_urls_fail_closed(bad):
    assert same_database(bad, MAIN_DIRECT)
