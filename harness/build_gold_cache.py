#!/usr/bin/env python3
"""Pré-computa o resultado do gold de cada tarefa InterCode -> tasks/gold_cache.json
(otimização a). Com o cache, o checker do InterCode NÃO sobe o container eval em
runtime nem recomputa nas repetições. Rodar uma vez (precisa de Docker).

  python harness/build_gold_cache.py                 # todas as tarefas intercode
  python harness/build_gold_cache.py --limit 5       # só as 5 primeiras (teste)
  python harness/build_gold_cache.py --ids a,b        # tarefas específicas
"""
import os
import sys
import json
import time
import argparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from docker_env import Container
import checkers

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
TASKS = os.path.join(ROOT, "tasks", "tasks.jsonl")
OUT = os.path.join(ROOT, "tasks", "gold_cache.json")


def apply_setup(ctr, task):
    for step in task.get("setup", []):
        ctr.exec(step["code"], timeout=600)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--image", default="clibench-ubuntu:0.1")
    ap.add_argument("--network", default="none")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--ids", default="")
    cfg = ap.parse_args()

    tasks = [json.loads(l) for l in open(TASKS, encoding="utf-8")
             if json.loads(l)["checker"]["type"] == "intercode_reward"]
    if cfg.ids:
        idset = set(cfg.ids.split(","))
        tasks = [t for t in tasks if t["id"] in idset]
    if cfg.limit:
        tasks = tasks[:cfg.limit]

    cache = {}
    if os.path.exists(OUT):  # permite execução incremental
        cache = json.load(open(OUT, encoding="utf-8"))

    t0 = time.time()
    for i, t in enumerate(tasks, 1):
        ctr = Container(cfg.image, network=cfg.network)
        try:
            ctr.start()
            apply_setup(ctr, t)
            cache[t["id"]] = checkers.compute_gold(t, ctr)
        except Exception as e:
            print(f"  ERROR {t['id']}: {e}")
        finally:
            ctr.stop()
        if i % 10 == 0 or i == len(tasks):
            print(f"  {i}/{len(tasks)}  ({time.time()-t0:.0f}s)")
            json.dump(cache, open(OUT, "w", encoding="utf-8"), ensure_ascii=False)

    json.dump(cache, open(OUT, "w", encoding="utf-8"), ensure_ascii=False)
    print(f"gold_cache: {len(cache)} tasks -> {OUT}")


if __name__ == "__main__":
    main()
