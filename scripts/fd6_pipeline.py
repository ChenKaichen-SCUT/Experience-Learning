"""Resume only completed logical stages, without opening held material during learning."""

import asyncio

from fd6_evaluate import evaluate, transfer
from fd6_paths import FD, LEARN, read
from fd6_resume_learning import resolved_learning as learn
from fd6_score import scored


async def main():
    while not all((FD / "runs" / ("learn-" + c + "-O.json")).is_file() for c in LEARN):
        await asyncio.sleep(5)
    await asyncio.gather(
        *(scored(read(FD / "runs" / ("learn-" + c + "-O.json"))) for c in LEARN)
    )
    await learn()
    await transfer()
    await evaluate()


if __name__ == "__main__":
    asyncio.run(main())
