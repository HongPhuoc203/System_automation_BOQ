"""Generate a benchmark-only override for the three isolated application services."""

from argparse import ArgumentParser
from pathlib import Path

import yaml


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--backend", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    tracer = Path(__file__).resolve().parent
    mounts = [{"type": "bind", "source": args.backend.resolve().as_posix(), "target": "/app", "read_only": True},
              {"type": "bind", "source": tracer.as_posix(), "target": "/benchmark-probe", "read_only": True}]
    roles = {"backend": "api", "celery_cad_worker": "cad", "celery_ai_worker": "ai"}
    services = {name: {"command": ["python", "/benchmark-probe/trace.py", role], "volumes": mounts}
                for name, role in roles.items()}
    args.output.write_text(yaml.safe_dump({"services": services}, sort_keys=False), encoding="utf-8")


if __name__ == "__main__":
    main()
