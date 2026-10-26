"""T-103 · Gestor de jobs: ejecución, errores, cancelación y persistencia."""
import threading

import pytest

from photonlocal.core.db import Database
from photonlocal.core.jobs import JobManager, selftest_job
from photonlocal.core.models import JobStatus
from photonlocal.core.repositories import JobRepository


@pytest.fixture
def repo(tmp_path) -> JobRepository:
    db = Database(tmp_path / "photonlocal.db")
    db.migrate()
    return JobRepository(db)


@pytest.fixture
def manager(repo):
    m = JobManager(repo, max_workers=1, persist_interval=0)
    m.register("selftest", selftest_job)
    yield m
    m.shutdown()


def test_job_termina_y_guarda_resultado(manager, repo):
    job = manager.submit("selftest", {"steps": 3, "delay": 0})
    done = manager.wait(job.id, timeout=5)
    assert done.status is JobStatus.DONE and done.progress == 1.0
    assert done.result == {"steps": 3}
    stored = repo.get(job.id)
    assert stored.status is JobStatus.DONE and stored.started_at and stored.finished_at


def test_progreso_y_mensajes(manager):
    seen = []

    def handler(ctx, params):
        for i in range(4):
            ctx.report(done=i + 1, total=4, message=f"{i + 1}/4")
            seen.append(manager.get(ctx.job_id).progress)

    manager.register("contar", handler)
    job = manager.submit("contar")
    manager.wait(job.id, timeout=5)
    assert seen == [0.25, 0.5, 0.75, 1.0]
    assert manager.get(job.id).message == "4/4"


def test_error_deja_el_job_en_failed(manager, repo):
    def falla(ctx, params):
        raise ValueError("ZIP corrupto")

    manager.register("falla", falla)
    job = manager.submit("falla")
    failed = manager.wait(job.id, timeout=5)
    assert failed.status is JobStatus.FAILED
    assert failed.error == "ValueError: ZIP corrupto"
    assert repo.get(job.id).status is JobStatus.FAILED


def test_cancelar_job_en_marcha(manager):
    started = threading.Event()

    def largo(ctx, params):
        started.set()
        while True:
            ctx.check_cancelled()
            ctx.report(message="trabajando")

    manager.register("largo", largo)
    job = manager.submit("largo")
    assert started.wait(5)
    assert manager.cancel(job.id) is True
    assert manager.wait(job.id, timeout=5).status is JobStatus.CANCELLED


def test_cancelar_job_que_aun_no_ha_empezado(manager):
    bloqueo = threading.Event()
    manager.register("espera", lambda ctx, p: bloqueo.wait(5))
    primero = manager.submit("espera")      # ocupa el único hilo
    segundo = manager.submit("selftest")    # queda en cola
    assert manager.cancel(segundo.id) is True
    assert manager.get(segundo.id).status is JobStatus.CANCELLED
    bloqueo.set()
    assert manager.wait(primero.id, timeout=5).status is JobStatus.DONE


def test_no_se_cancela_un_job_terminado(manager):
    job = manager.submit("selftest", {"steps": 1, "delay": 0})
    manager.wait(job.id, timeout=5)
    assert manager.cancel(job.id) is False


def test_tipo_desconocido(manager):
    with pytest.raises(KeyError):
        manager.submit("no-existe")


def test_version_sube_con_cada_cambio(manager):
    job = manager.submit("selftest", {"steps": 5, "delay": 0})
    manager.wait(job.id, timeout=5)
    assert manager.version(job.id) >= 7  # RUNNING + 5 pasos + DONE
