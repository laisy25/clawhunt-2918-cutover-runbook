"""The freeze must stop the staged environment while production keeps accepting writes."""
import pytest
from fastapi import HTTPException

import app.main as main_module
import app.switch_state as switch_state


@pytest.fixture
def frozen(monkeypatch):
    monkeypatch.setattr(main_module, "is_on", lambda key: key == switch_state.FREEZE)
    return True


@pytest.fixture
def thawed(monkeypatch):
    monkeypatch.setattr(main_module, "is_on", lambda key: False)
    return True


def test_stage_role_refused_while_frozen(frozen):
    with pytest.raises(HTTPException) as excinfo:
        main_module._guard_write(role="stage")
    assert excinfo.value.status_code == 423


def test_production_role_still_writable_while_stage_frozen(frozen):
    main_module._guard_write(role="prod")  # must not raise


def test_stage_role_writable_after_unfreeze(thawed):
    main_module._guard_write(role="stage")  # must not raise


def test_maintenance_entry_serves_503_with_retry_after(frozen, monkeypatch):
    monkeypatch.setattr(main_module, "is_on", lambda key: key == switch_state.MAINTENANCE)
    response = main_module.workbench_entry()
    assert response.status_code == 503
    assert response.headers["retry-after"] == "300"
