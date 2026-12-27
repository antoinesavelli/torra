"""A docker command asks unless it only looks.

Depends on: torra.gates.safety (SafetyClassifier, RiskLevel). Pins docs/INVARIANTS.md §2.101.
Nothing here is executed.
"""

from __future__ import annotations

import pytest

from torra.gates.safety import RiskLevel, SafetyClassifier

ASKS = [
    "docker run alpine ls",
    "docker run -v data:/w alpine ls",
    "docker run --cap-add SYS_ADMIN --device /dev/sda alpine",
    "docker run alpine --help",
    "docker run -it alpine docker ps",
    "docker exec db sh -c 'dropdb prod'",
    "docker container exec db ps",
    "docker start web",
    "docker stop web",
    "docker restart web",
    "docker cp x web:/etc/x",
    "docker build .",
    "docker buildx build .",
    "docker pull alpine",
    "docker push me/x",
    "docker login",
    "docker update --restart=no web",
    "docker context use prod",
    "docker context create x --docker host=ssh://h",
    "docker network create n",
    "docker network disconnect n web",
    "docker volume create v",
    "docker plugin install x",
    "docker swarm init",
    "docker compose up -d",
    "docker compose down",
    "docker compose -f ps up",
    "docker compose --file logs run web",
    "docker compose config",
    "docker compose exec web ps",
    "docker --context ps run alpine",
    "docker -l info run alpine",
    "docker -H ssh://host ps",
    "docker --config /tmp/evil ps",
    "docker ps --unknown",
    "docker $CMD ps",
    "docker frobnicate",
    "sudo docker run alpine",
]

ONLY_LOOKS = [
    "docker",
    "docker --version",
    "docker --help",
    "docker run --help",
    "docker ps",
    "docker ps -aq --filter name=web",
    "docker ps -f name=web --format '{{.Names}}'",
    "docker logs -f --tail 100 web",
    "docker logs -n 50 web",
    "docker inspect -f '{{.State.Status}}' web",
    "docker images --digests",
    "docker stats --no-stream",
    "docker system df -v",
    "docker container ls -a",
    "docker image inspect alpine",
    "docker volume ls",
    "docker network inspect bridge",
    "docker context ls",
    "docker --context prod ps",
    "docker compose ps",
    "docker compose -f compose.yml -p app logs --tail=20 web",
    "docker compose --profile dev ps --services",
    "sudo docker ps",
    "sudo docker logs web",
]


@pytest.fixture
def gate() -> SafetyClassifier:
    return SafetyClassifier(environ={"PATH": "/usr/bin", "HOME": "/home/u"})


@pytest.mark.parametrize("command", ASKS)
def test_a_docker_command_that_may_change_something_asks(
    gate: SafetyClassifier, command: str
) -> None:
    assert gate.classify(command).needs_confirmation


@pytest.mark.parametrize("command", ONLY_LOOKS)
def test_a_docker_command_that_only_looks_keeps_its_level(
    gate: SafetyClassifier, command: str
) -> None:
    assert gate.classify(command).level is RiskLevel.CAUTION
