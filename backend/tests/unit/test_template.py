"""Guards against drift between template.yaml and the test fixtures/config."""

from pathlib import Path

import yaml

from app.repo.schema import TABLE_KEYS, TASKS_STATUS_INDEX

TEMPLATE = Path(__file__).resolve().parents[3] / "template.yaml"


class _CfnLoader(yaml.SafeLoader):
    """Reads CloudFormation short-form tags (!Ref, !Sub, ...) as plain values."""


def _any_tag(loader, _suffix, node):
    if isinstance(node, yaml.ScalarNode):
        return loader.construct_scalar(node)
    if isinstance(node, yaml.SequenceNode):
        return loader.construct_sequence(node)
    return loader.construct_mapping(node)


_CfnLoader.add_multi_constructor("!", _any_tag)


def _resources():
    return yaml.load(TEMPLATE.read_text(), Loader=_CfnLoader)["Resources"]


def test_every_table_is_on_demand_with_expected_hash_key():
    tables = {
        props["Properties"]["TableName"].split("-")[-1]: props["Properties"]
        for props in _resources().values()
        if props["Type"] == "AWS::DynamoDB::Table"
    }
    assert set(tables) == set(TABLE_KEYS)
    for logical, props in tables.items():
        assert props["BillingMode"] == "PAY_PER_REQUEST"
        assert props["KeySchema"] == [{"AttributeName": TABLE_KEYS[logical], "KeyType": "HASH"}]


def test_tasks_table_has_status_index():
    tasks = _resources()["TasksTable"]["Properties"]
    (gsi,) = tasks["GlobalSecondaryIndexes"]
    assert gsi["IndexName"] == TASKS_STATUS_INDEX
    assert [k["AttributeName"] for k in gsi["KeySchema"]] == ["status", "created_at"]


def test_function_gets_every_table_name_from_the_stack():
    env = _resources()["ApiFunction"]["Properties"]["Environment"]["Variables"]
    for logical in TABLE_KEYS:
        assert f"TABLE_{logical.upper()}" in env
