"""Songs generated at once: the language model's row gathering. (Grouping songs into one run is the
Rust service's queue, tested in src/tests/cli/http_parity.py.)"""

from threading import Thread
import unittest

from acemusic.lm.stages import RowGroup


class RowGroupTest(unittest.TestCase):
    def test_rows_of_one_stage_decode_together(self):
        """Three jobs ask for a stage; one batch takes the three, later stages come one by one."""
        group = RowGroup(3)
        answers = {}

        def job(index, stages):
            for stage in stages:
                answers.setdefault(index, []).append(group.decode({"stage": stage, "sampling": (1,), "job": index}))
            group.finish()

        threads = [
            Thread(target=job, args=(0, ["plan", "music"])),
            Thread(target=job, args=(1, ["plan", "abc", "music"])),
            Thread(target=job, args=(2, ["plan"])),
        ]
        for thread in threads:
            thread.start()
        batches = []
        while (batch := group.next_batch()) is not None:
            batches.append((batch[0]["stage"], sorted(r["job"] for r in batch)))
            group.deliver(batch, [f"{r['stage']}-{r['job']}" for r in batch])
        for thread in threads:
            thread.join()
        self.assertEqual(batches[0], ("plan", [0, 1, 2]))
        # Job 0 waits at the music stage while job 1 writes its score; then both decode music tokens together.
        self.assertEqual(batches[1:], [("abc", [1]), ("music", [0, 1])])
        self.assertEqual(answers[1], ["plan-1", "abc-1", "music-1"])

    def test_a_failed_decode_reaches_its_rows(self):
        group = RowGroup(1)
        failure = []
        thread = Thread(
            target=lambda: failure.append(
                self.assertRaises(RuntimeError, group.decode, {"stage": "music", "sampling": ()})
            )
        )
        thread.start()
        batch = group.next_batch()
        group.deliver(batch, [RuntimeError("out of memory")])
        thread.join()
        group.finish()
        self.assertIsNone(group.next_batch())


if __name__ == "__main__":
    unittest.main()
