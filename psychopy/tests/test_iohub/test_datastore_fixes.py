"""Headless regression tests for ioHub DataStoreFile PyTables 3 and Python 3 fixes."""

import types

from psychopy.iohub.datastore import DataStoreFile


def test_init_with_default_iohub_settings_and_early_extend_cv(tmp_path):
    ds = DataStoreFile("default.hdf5", str(tmp_path))
    try:
        assert ds.settings == {}
        assert ds._EXP_COND_DTYPE is None
        assert ds.extendConditionVariableTable(1, 1, [42]) is False
    finally:
        ds.close()


def test_group_node_for_event_creates_custom_device_group_pytables3(tmp_path):
    custom_event = types.SimpleNamespace(
        PARENT_DEVICE=types.SimpleNamespace(DEVICE_TYPE_STRING="CustomSensor")
    )
    ds = DataStoreFile("custom_group.hdf5", str(tmp_path), iohub_settings={})
    try:
        group = ds.groupNodeForEvent(custom_event)
        assert group._v_name == "customsensor"
        assert group._v_pathname == "/data_collection/events/customsensor"
        # Second lookup returns the existing group node without recreating it.
        again = ds.groupNodeForEvent(custom_event)
        assert again._v_pathname == group._v_pathname
    finally:
        ds.close()


def test_create_or_update_experiment_entry_matches_existing_id_without_duplicates(tmp_path):
    ds = DataStoreFile(
        "experiments.hdf5",
        str(tmp_path),
        iohub_settings={"multiple_sessions": True},
    )
    try:
        id_alpha = ds.createOrUpdateExperimentEntry(
            [0, "exp_alpha", "Alpha", "First experiment", "1.0"]
        )
        id_beta = ds.createOrUpdateExperimentEntry(
            [0, "exp_beta", "Beta", "Second experiment", "1.0"]
        )
        assert id_alpha == 1
        assert id_beta == 2
        assert ds.TABLES["EXPERIMENT_METADETA"].nrows == 2

        # Matching the first row must return id 1, not the last cursor row (2)
        # and not append a duplicate row due to bytes vs str mismatch.
        reloaded_alpha = ds.createOrUpdateExperimentEntry(
            [0, "exp_alpha", "Alpha", "First experiment", "1.0"]
        )
        assert reloaded_alpha == 1
        assert ds.active_experiment_id == 1
        assert ds.TABLES["EXPERIMENT_METADETA"].nrows == 2

        # Bytes input for the same code must also match without duplicating.
        reloaded_alpha_bytes = ds.createOrUpdateExperimentEntry(
            [0, b"exp_alpha", "Alpha", "First experiment", "1.0"]
        )
        assert reloaded_alpha_bytes == 1
        assert ds.TABLES["EXPERIMENT_METADETA"].nrows == 2

        reloaded_beta = ds.createOrUpdateExperimentEntry(
            [0, "exp_beta", "Beta", "Second experiment", "1.0"]
        )
        assert reloaded_beta == 2
        assert ds.TABLES["EXPERIMENT_METADETA"].nrows == 2
    finally:
        ds.close()


def test_check_if_session_code_exists_handles_str_and_bytes(tmp_path):
    ds = DataStoreFile(
        "sessions.hdf5",
        str(tmp_path),
        iohub_settings={"multiple_sessions": True},
    )
    try:
        assert ds.checkIfSessionCodeExists("S001") is False

        ds.createOrUpdateExperimentEntry([0, "exp_alpha", "Alpha", "desc", "1.0"])
        ds.createExperimentSessionEntry({
            "code": "S001",
            "name": "Session 1",
            "comments": "",
            "user_variables": "{}",
        })

        assert ds.checkIfSessionCodeExists("S001") is True
        assert ds.checkIfSessionCodeExists(b"S001") is True
        assert ds.checkIfSessionCodeExists("S999") is False

        # Switching active experiment scopes the session check to that experiment.
        ds.createOrUpdateExperimentEntry([0, "exp_beta", "Beta", "desc", "1.0"])
        assert ds.checkIfSessionCodeExists("S001") is False
    finally:
        ds.close()


def test_init_condition_variable_table_sets_active_runtime_table_and_extends(tmp_path):
    ds = DataStoreFile("condvars.hdf5", str(tmp_path), iohub_settings={})
    try:
        dtype = [("trial_id", "i4"), ("cond", "S16")]
        assert ds.initConditionVariableTable(1, 1, dtype) is True
        assert ds._activeRunTimeConditionVariableTable is not None
        assert ds._activeRunTimeConditionVariableTable is ds.TABLES["EXP_CV"]

        assert ds.extendConditionVariableTable(1, 1, [10, b"go"]) is True
        ds.flush()
        assert ds._activeRunTimeConditionVariableTable.nrows == 1

        # Re-opening the existing condition variable table keeps it assigned.
        assert ds.initConditionVariableTable(1, 2, dtype) is True
        assert ds._activeRunTimeConditionVariableTable is ds.TABLES["EXP_CV"]
    finally:
        ds.close()
