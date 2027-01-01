"""Builds the solutions in this folder that read input and compares them with slow, obvious answers.

    python3 -W error -m unittest discover -s AlgAndDS -p 'test_*.py'

Needs g++ or clang++ (or the compiler named in CXX). Without one every test is skipped.
"""

from __future__ import annotations

import heapq
import itertools
import math
import os
import random
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
CXX = os.environ.get("CXX") or shutil.which("g++") or shutil.which("clang++")


@unittest.skipUnless(CXX, "no C++ compiler")
class TestNotes(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)

    def program(self, source: str) -> str:
        out = str(Path(self.tmp.name) / Path(source).stem)
        flags = ["-std=c++17", "-O1", "-g", "-w", "-fsanitize=address,undefined", "-fno-sanitize-recover=all"]
        built = subprocess.run([CXX, *flags, str(HERE / source), "-o", out], capture_output=True, text=True)
        self.assertEqual(built.returncode, 0, built.stderr)
        return out

    def answer(self, program: str, text: str) -> str:
        env = dict(os.environ, ASAN_OPTIONS="detect_leaks=0")
        ran = subprocess.run([program], input=text, capture_output=True, text=True, timeout=20, env=env)
        self.assertEqual(ran.returncode, 0, ran.stderr)
        return ran.stdout

    def test_assembly_line(self) -> None:
        program = self.program("Assembly Line Scheduling/Assembly_Line.cpp")
        rng = random.Random(1)
        for n in (1, 2, 3, 5, 7):
            e, x = ([rng.randint(1, 9) for _ in range(2)] for _ in range(2))
            a = [[rng.randint(1, 9) for _ in range(n)] for _ in range(2)]
            t = [[rng.randint(1, 9) for _ in range(n - 1)] for _ in range(2)]

            def cost(path: tuple[int, ...]) -> int:
                moves = sum(t[path[i]][i] for i in range(n - 1) if path[i] != path[i + 1])
                return e[path[0]] + x[path[-1]] + moves + sum(a[line][i] for i, line in enumerate(path))

            rows = [[n], e, x, *a, *t]
            lines = self.answer(program, "\n".join(" ".join(map(str, r)) for r in rows) + "\n").split("\n")
            self.assertEqual(int(lines[0]), min(map(cost, itertools.product((0, 1), repeat=n))))
            path = tuple(int(row.split()[0]) - 1 for row in lines[1 : n + 1])
            self.assertEqual(cost(path), int(lines[0]))

    def test_counting(self) -> None:
        program = self.program("Counting/Counting.cpp")
        rng = random.Random(2)
        keys = [rng.randint(1, 12) for _ in range(40)]
        queries = list(itertools.product(range(1, 13), repeat=2))  # with a range of one key, and back to front
        rows = [f"{len(keys)} 12 {len(queries)}", *(f"{a} {b}" for a, b in queries), *map(str, keys)]
        want = [sum(min(q) <= k <= max(q) for k in keys) for q in queries]
        self.assertEqual(list(map(int, self.answer(program, "\n".join(rows) + "\n").split())), want)

    def test_rod_cutting(self) -> None:
        program = self.program("Rod Cutting/RodCutting.cpp")
        rng = random.Random(3)
        for n in (1, 2, 4, 7, 10):
            price = sorted(rng.randint(1, 30) for _ in range(n))
            best = [0]
            for length in range(1, n + 1):
                best.append(max(price[cut - 1] + best[length - cut] for cut in range(1, length + 1)))
            first, pieces = self.answer(program, f"{n}\n{' '.join(map(str, price))}\n").split("\n")[:2]
            cuts = list(map(int, pieces.split()))
            self.assertEqual((int(first), sum(cuts), sum(price[c - 1] for c in cuts)), (best[n], n, best[n]))

    def test_matrix_chain(self) -> None:
        program = self.program("Matrix Chain/MatrixChain.cpp")
        rng = random.Random(4)
        for n in (1, 2, 3, 6, 11):
            p = [rng.randint(1, 20) for _ in range(n + 1)]

            def least(i: int, j: int, memo: dict[tuple[int, int], int]) -> int:
                if i == j:
                    return 0
                if (i, j) not in memo:
                    memo[i, j] = min(least(i, k, memo) + least(k + 1, j, memo) + p[i] * p[k + 1] * p[j + 1] for k in range(i, j))
                return memo[i, j]

            first, order = self.answer(program, f"{n}\n{' '.join(map(str, p))}\n").split("\n")[:2]
            stack: list[tuple[int, int, int]] = []  # rows, columns, cost
            for word in order.split():  # brackets and numbers stand apart, as the problem asks
                if word == ")":
                    right, left = stack.pop(), stack.pop()
                    self.assertEqual(left[1], right[0])
                    stack.append((left[0], right[1], left[2] + right[2] + left[0] * left[1] * right[1]))
                elif word != "(":
                    stack.append((p[int(word) - 1], p[int(word)], 0))
            self.assertEqual([int(s) for s in order.split() if s.isdigit()], list(range(1, n + 1)))
            self.assertEqual((int(first), stack), (least(0, n - 1, {}), [(p[0], p[n], int(first))]))

    def test_dijkstra(self) -> None:
        program = self.program("Dijkstra/Dijkstra.cpp")
        rng = random.Random(5)
        graphs = []
        for n in (2, 5, 9):
            ring = [(i, i % n + 1, rng.randint(1, 50)) for i in range(1, n + 1)]
            graphs.append((n, ring + [(rng.randint(1, n), rng.randint(1, n), rng.randint(1, 50)) for _ in range(3 * n)]))
        # A chain where taking the vertex with the smallest number first doubles the work at every step
        chain, n = [], 59
        for k in range(0, n - 2, 2):
            weight = 2 ** ((n - 3 - k) // 2)
            a, b, c = n - k, n - k - 1, n - k - 2
            chain += [(a, c, 2 * weight), (a, b, 0), (b, c, weight)]
        renamed = {n: 1, 1: n}
        graphs.append((n, [(renamed.get(a, a), renamed.get(b, b), w) for a, b, w in chain]))
        for n, edges in graphs:
            dist = [0] + [math.inf] * (n - 1)
            for _ in range(n):
                for a, b, w in edges:
                    dist[b - 1] = min(dist[b - 1], dist[a - 1] + w)
            text = "\n".join([f"{n} {len(edges)}", *(f"{a} {b} {w}" for a, b, w in edges)])
            self.assertEqual(int(self.answer(program, text + "\n")), max(dist))

    def test_huffman(self) -> None:
        program = self.program("Huffman/Huffmann.cpp")
        rng = random.Random(6)
        for n in (1, 2, 3, 4, 5, 8, 9, 26):
            counts = [rng.randint(1, 60) for _ in range(n)]
            heap, bits = list(counts), 0
            heapq.heapify(heap)
            while len(heap) > 1:
                joined = heapq.heappop(heap) + heapq.heappop(heap)
                bits += joined
                heapq.heappush(heap, joined)
            rows = [str(n), *(f"{chr(97 + i)} {c}" for i, c in enumerate(counts)), str(sum(counts))]
            fixed = max(1, math.ceil(math.log2(n))) * sum(counts)
            self.assertEqual(list(map(int, self.answer(program, "\n".join(rows) + "\n").split())), [fixed, bits])

    def test_segment_tree(self) -> None:
        program = self.program("Segmented Tree/2357.cpp")
        rng = random.Random(7)
        for n in (1, 2, 9):
            values = [rng.randint(1, 99) for _ in range(n)]
            ranges = [(a, b) for a in range(1, n + 1) for b in range(a, n + 1)]
            rows = [f"{n} {len(ranges)}", *map(str, values), *(f"{a} {b}" for a, b in ranges)]
            want = [f(values[a - 1 : b]) for a, b in ranges for f in (min, max)]
            self.assertEqual(list(map(int, self.answer(program, "\n".join(rows) + "\n").split())), want)

    def test_sorting(self) -> None:
        rng = random.Random(8)
        keys = [rng.randint(-50, 50) for _ in range(60)]
        want = sorted(keys, reverse=True)
        for source in ("Insertion/Insertion.cpp", "Merge/Merge.cpp", "Heapsort/Heapsort.cpp"):
            head = "60 7" if source.startswith("Heapsort") else "60"
            out = self.answer(self.program(source), "\n".join([head, *map(str, keys)]) + "\n")
            self.assertEqual(list(map(int, out.split())), want, source)

    def test_priority_queue(self) -> None:
        program = self.program("Priority Queue/Priorityqueue.cpp")
        rng = random.Random(9)
        held: list[int] = []
        taken, rows = [], []
        for _ in range(200):
            if held and rng.random() < 0.4:
                held.sort()
                taken.append(held.pop())
                rows.append("2")
            else:
                held.append(rng.randint(1, 1000))
                rows.append(f"1 {held[-1]}")
        out = list(map(int, self.answer(program, "\n".join([*rows, "0"]) + "\n").split()))
        self.assertEqual((out[: len(taken)], sorted(out[len(taken) :])), (taken, sorted(held)))

    def test_topological_sort_and_components(self) -> None:
        order_of = self.program("TopologicalSort/TopologicalSort.cpp")
        edges = [(5, 1), (1, 3), (5, 3), (2, 4)]
        text = "\n".join([f"5 {len(edges)}", *(f"{a} {b}" for a, b in edges)]) + "\n"
        flag, *order = map(int, self.answer(order_of, text).split())
        self.assertEqual((flag, sorted(order)), (1, [1, 2, 3, 4, 5]))
        self.assertTrue(all(order.index(a) < order.index(b) for a, b in edges))
        self.assertEqual(self.answer(order_of, "3 3\n1 2\n2 3\n3 1\n").split(), ["0"])
        count = self.program("ConnectedComponent/ConnectedComponent.cpp")
        self.assertEqual(self.answer(count, "6 3\n1 2\n2 3\n4 5\n").split(), ["3"])

    def test_class_notes_run_clean(self) -> None:
        self.assertEqual(self.answer(self.program("ClassesC/virtual.cpp"), "").count("Parent"), 2)
        self.answer(self.program("Pointers/node.cpp"), "")


if __name__ == "__main__":
    unittest.main()
