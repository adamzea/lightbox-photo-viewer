import queue
import threading
import time

from lightbox.library import PhotoItem
from lightbox.loader import FolderLoader
from lightbox.metadata import PhotoMeta


def make_items(prefix, n):
    return [PhotoItem("/%s/%d.jpg" % (prefix, i), "%d.jpg" % i, "JPG", 1, 0.0)
            for i in range(n)]


class Harness:
    """Runs loader callbacks on the test thread, like a main loop would."""

    def __init__(self):
        self.q = queue.Queue()
        self.metas = []
        self.thumbs = []
        self.loader = FolderLoader(
            read_meta=self.read_meta, make_thumb=self.make_thumb,
            on_meta=lambda batch: self.metas.extend(i for i, _, _ in batch),
            on_thumb=lambda item, pb: self.thumbs.append(item),
            on_progress=lambda *a: None,
            post=lambda fn, *args: self.q.put((fn, args)))

    def read_meta(self, item):
        time.sleep(0.002)
        return PhotoMeta(rating=1)

    def make_thumb(self, item, meta, px):
        time.sleep(0.005)
        return "pixbuf:" + item.path

    def pump(self, seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            try:
                fn, args = self.q.get(timeout=0.02)
            except queue.Empty:
                continue
            fn(*args)


# Review Focus 5: switching folders mid-load never delivers old results.
def test_old_generation_results_are_dropped():
    h = Harness()
    old = make_items("old", 200)
    new = make_items("new", 20)
    h.loader.start(old, 128)
    time.sleep(0.05)          # workers are busy with the old folder ...
    h.loader.start(new, 128)  # ... when the user opens another one.
    h.pump(2.0)
    assert h.metas and h.thumbs
    assert all(i.path.startswith("/new/") for i in h.metas)
    assert all(i.path.startswith("/new/") for i in h.thumbs)
    assert len({id(i) for i in h.thumbs}) == 20
    assert len({id(i) for i in h.metas}) == 20


def test_prioritize_moves_items_forward():
    h = Harness()
    gate = threading.Event()
    original = h.make_thumb

    def slow_thumb(item, meta, px):
        gate.wait(1.0)
        return original(item, meta, px)

    h.loader._make_thumb = slow_thumb
    items = make_items("p", 100)
    h.loader.start(items, 128)
    h.loader.prioritize(items[90:95])
    gate.set()
    h.pump(1.0)
    first = [int(i.name.split(".")[0]) for i in h.thumbs[3:8]]
    assert set(first) <= set(range(90, 95)) | set(range(0, 10))
    assert any(n >= 90 for n in [int(i.name.split(".")[0]) for i in h.thumbs[:10]])
