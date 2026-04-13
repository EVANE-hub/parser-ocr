from pathlib import Path

from app.repositories.task_repository import TaskRepository


def test_create_and_fetch_task(tmp_path: Path):
    db_file = tmp_path / "tasks.db"
    repo = TaskRepository(db_file)

    task_id = repo.create_task(
        file_name="doc.pdf",
        file_path="/tmp/doc.pdf",
        backend="pipeline",
        options={"lang": "ch"},
        priority=5,
    )

    task = repo.get_task(task_id)
    assert task is not None
    assert task["task_id"] == task_id
    assert task["status"] == "pending"


def test_get_next_task_is_atomic(tmp_path: Path):
    db_file = tmp_path / "tasks.db"
    repo = TaskRepository(db_file)

    task_id = repo.create_task(
        file_name="a.pdf",
        file_path="/tmp/a.pdf",
        backend="pipeline",
        options={"lang": "en"},
        priority=1,
    )

    task = repo.get_next_task(worker_id="worker-1")
    assert task is not None
    assert task["task_id"] == task_id

    task_again = repo.get_next_task(worker_id="worker-2")
    assert task_again is None
