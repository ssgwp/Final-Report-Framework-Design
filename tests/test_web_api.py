"""API tests for the hospital-testing web UI (web_api.py)."""

import time

import pytest

fastapi = pytest.importorskip("fastapi")
from fastapi.testclient import TestClient

from web_api import app


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client


def test_info_lists_modes_and_defaults(client):
    response = client.get("/api/info")
    assert response.status_code == 200
    body = response.json()
    ids = {mode["id"] for mode in body["modes"]}
    assert ids == {"auto", "calibrate", "trace", "csv"}
    assert body["defaults"]["number_of_doctors"] >= 1
    assert any(item["id"] == "patient_input_template.csv" for item in body["templates"])


def test_template_download(client):
    response = client.get("/api/templates/hospital_config_template.csv")
    assert response.status_code == 200
    assert b"number_of_doctors" in response.content


def test_preview_sample_workbook(client):
    response = client.post("/api/preview", data={"mode": "trace", "use_sample": "true"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["ok"] is True
    assert "Patient_Log" in body["sheets"]
    assert body["sheets"]["Patient_Log"]["rows"] > 0


def test_preview_uploaded_workbook(client):
    from pathlib import Path

    path = Path("data_input/Patient_Log_Sample.xlsx")
    with path.open("rb") as handle:
        response = client.post(
            "/api/preview",
            data={"mode": "trace", "use_sample": "false"},
            files={"workbook": (path.name, handle, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["ok"] is True
    assert body["files"]["workbook"] == path.name
    assert "Patient_Log" in body["sheets"]


def test_preview_workbook_requires_file(client):
    response = client.post("/api/preview", data={"mode": "trace", "use_sample": "false"})
    assert response.status_code == 400
    assert "workbook" in response.json()["detail"].lower()


def test_csv_sample_job_completes(client):
    create = client.post("/api/jobs", data={
        "mode": "csv",
        "hospital_name": "Test Clinic",
        "use_sample": "true",
        "number_of_doctors": "3",
        "clinic_duration": "480",
        "booking_grace_period": "15",
        "time_slot_duration": "30",
        "simulation_replications": "1",
    })
    assert create.status_code == 200, create.text
    job_id = create.json()["job_id"]

    deadline = time.time() + 60
    status = "running"
    while time.time() < deadline:
        status = client.get(f"/api/jobs/{job_id}").json()["status"]
        if status != "running":
            break
        time.sleep(0.2)
    assert status == "done", client.get(f"/api/jobs/{job_id}").json()

    result = client.get(f"/api/jobs/{job_id}/result").json()
    assert result["hospital_name"] == "Test Clinic"
    assert result["kind"] == "single_day"
    assert "hybrid" in result["comparison"]
    assert "baseline" in result["comparison"]
    assert result["comparison"]["hybrid"]["throughput"] > 0
    assert result["patient_count"] > 0

    summary = client.get(f"/api/jobs/{job_id}/download/summary")
    assert summary.status_code == 200
    assert "scenario" in summary.text
