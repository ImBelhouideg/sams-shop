"""Re-run the Part 6 lifecycle checks against the Part 7 image on separate ports."""
import sys

import lab6 as lab
from performance7 import REV


def recovery():
    tag = "sams-shop:" + REV
    image = lab.inspect(tag)[0]
    assert image["Config"]["Labels"]["org.opencontainers.image.revision"] == REV
    lab.REV, lab.TAG, lab.ID = REV, tag, image["Id"]
    for service in ("web", "worker", "dispatcher"):
        lab.services[service]["image"] = tag
    for cfg in lab.services.values():
        if "ports" in cfg:
            cfg["ports"] = [p.replace("191", "192") for p in cfg["ports"]]
    lab.proxy = 19200
    lab.cache = lab.redis.Redis(port=19202, socket_timeout=3)
    lab.broker = lab.redis.Redis(port=19203, db=1, socket_timeout=3)
    lab.scenario(lab.failure, database_port=19201)


if __name__ == "__main__":
    if sys.argv[1:] != ["--inject"]:
        sys.exit("Use --inject for the isolated lifecycle probes")
    recovery()
