"""Deterministic protocol peer for native service tests; never imports model libraries."""

import json
import os
from pathlib import Path
import sys
import threading
import time

out = Path(sys.argv[sys.argv.index("--out") + 1])
root = out / "versions"
(out / "engine.pid").write_text(str(os.getpid()))
(out / "engine-args.json").write_text(json.dumps(sys.argv[1:]))
with (out / "engine-starts.jsonl").open("a") as launches:
    launches.write(json.dumps({"pid": os.getpid(), "loop_depth": os.environ.get("ACEMUSIC_LOOP_DEPTH")}) + "\n")
info = dict(
    loop_depth=int(os.environ.get("ACEMUSIC_LOOP_DEPTH", "2")),
    readiness="warming" if os.environ.get("FAKE_WARMUP_GATE") else "ready",
    max_batch=2,
    flash_precision=(sys.argv[sys.argv.index("--bits") + 1] if "--bits" in sys.argv else "4") + "-bit",
    can_initialize=True,
    mode="live",
    sampling_defaults={},
    warmup_seconds=0,
)
lock = threading.Lock()
active = {}
threads = []


def send(value):
    with lock:
        print(json.dumps(dict(version=1, **value)), flush=True)


def run(spec):
    sequence = 0

    def fact(kind, **values):
        nonlocal sequence
        sequence += 1
        send(
            dict(
                kind=kind,
                job=spec["id"],
                attempt=spec["attempt"],
                sequence=sequence,
                **values,
            )
        )

    fact("started")
    if spec["options"]["caption"] == "crash":
        os._exit(9)
    event = active[spec["id"]]
    event.wait(spec["options"].get("duration", 0.3))
    checkpoint = f"compute-{spec['attempt']}.npz"
    (root / spec["id"] / checkpoint).write_text("fake checkpoint")
    fact("checkpoint", file=checkpoint, samples=0)
    fact("finished", outcome="paused" if event.is_set() else "complete")


def group(specs):
    workers = [threading.Thread(target=run, args=(spec,)) for spec in specs]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join()
    active.clear()
    send(dict(kind="idle"))


def finish_warmup():
    gate = Path(os.environ["FAKE_WARMUP_GATE"])
    while not gate.exists():
        time.sleep(0.02)
    if os.environ.get("FAKE_STARTUP_PROGRESS"):
        for name, seconds in [("Language model", 1.25), ("DSpark drafter", 0.75), ("DiT", 2.5), ("Audio decoder", 0.5)]:
            send(
                dict(
                    kind="model_load",
                    data=dict(name=name, backend="fixture", path="/fixture/" + name, status="loaded", seconds=seconds),
                )
            )
        send(
            dict(
                kind="hardware",
                data=dict(
                    device="Fixture Mac",
                    platform="macOS · arm64",
                    gpus=[
                        dict(
                            name="Fixture GPU",
                            memory_kind="Unified memory",
                            total_bytes=48 * 2**30,
                            available_bytes=20 * 2**30,
                            available_estimate=True,
                        )
                    ],
                ),
            )
        )
        for component, seconds in [("lm", 4.2), ("dit", 2.3), ("decoder", 1.1)]:
            send(dict(kind="model_warmup", data=dict(component=component, status="warmed", seconds=seconds)))
    info["readiness"] = "failed" if os.environ.get("FAKE_WARMUP_FAIL") else "ready"
    send(dict(kind="capabilities", data=info))


send(dict(kind="capabilities", data=info))
if os.environ.get("FAKE_WARMUP_GATE"):
    threading.Thread(target=finish_warmup, daemon=True).start()
for line in sys.stdin:
    message = json.loads(line)
    op, data = message["op"], message.get("data", {})
    try:
        if op == "shutdown":
            for event in list(active.values()):
                event.set()
            for thread in threads:
                thread.join()
            break
        if op == "hello":
            result = dict(protocol=1, info=info)
        elif op == "cover_check":
            # Status queries inspect this optional dependency without loading it.
            result = {"ready": False, "folder": None, "python": None}
        elif op == "import":
            result = {"records": [], "next": None}
        elif op == "validate":
            result = {"missing": False}
        elif op in ("normalize", "normalize_next"):
            seed_context = data
            if op == "normalize_next":
                data = data["input"]
            if not data.get("caption"):
                raise ValueError("caption is required")
            result = dict(
                options=dict(data, seed=data.get("seed", 1), flash_precision="4-bit", loop_depth=info["loop_depth"]),
                schema=1,
                batch_count=int(data.get("batch") or 1),
                group_key=str(data.get("concurrency", 1)),
                capacity=min(data.get("concurrency", 1), 2),
            )
            if op == "normalize_next" and result["options"]["seed"] == seed_context["first_seed"]:
                result["options"]["seed"] += seed_context["index"]
        elif op == "start":
            assert not active
            for spec in data["jobs"]:
                active[spec["id"]] = threading.Event()
            thread = threading.Thread(target=group, args=(data["jobs"],))
            threads.append(thread)
            thread.start()
            result = {"accepted": True}
        elif op == "cancel":
            if data["id"] in active:
                active[data["id"]].set()
            result = {"accepted": True}
        else:
            raise ValueError(f"Unsupported fake operation {op}")
        send(dict(request=message["request"], result=result))
    except Exception as error:
        send(dict(request=message["request"], error=str(error)))
