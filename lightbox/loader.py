"""Background loading of metadata and thumbnails for an opened folder.

One thread reads metadata for every photo (needed for sorting and filtering);
a few threads make thumbnails, visible ones first. Results are handed to the
main loop through `post` (GLib.idle_add by default). Each start() begins a new
generation, and results from an older generation are dropped on delivery, so
switching folders never shows photos from the previous one.
"""

import collections
import threading
import time


class FolderLoader:
    def __init__(self, read_meta, make_thumb, on_meta, on_thumb, on_progress,
                 post=None, thumb_workers=3):
        """read_meta(item) -> PhotoMeta; make_thumb(item, meta, px) -> pixbuf or None.

        on_meta(list of (item, meta, serial)), on_thumb(item, pixbuf) and
        on_progress(meta_done, thumbs_done, total) run on the main loop.
        """
        if post is None:
            from gi.repository import GLib

            def post(fn, *args):
                GLib.idle_add(lambda: fn(*args) and False)
        self._post = post
        self._read_meta = read_meta
        self._make_thumb = make_thumb
        self._on_meta = on_meta
        self._on_thumb = on_thumb
        self._on_progress = on_progress
        self._cond = threading.Condition()
        self._gen = 0
        self._meta_queue = collections.deque()
        self._thumb_queue = collections.deque()
        self._px = 192
        self._total = 0
        self._meta_done = 0
        self._thumbs_done = 0
        self._pending_meta = {}
        self._outbox = []            # finished thumbnails waiting for the main loop
        self._flush_posted = False
        threads = [threading.Thread(target=self._meta_worker, daemon=True,
                                    name="lightbox-meta")]
        threads += [threading.Thread(target=self._thumb_worker, daemon=True,
                                     name="lightbox-thumb-%d" % i)
                    for i in range(thumb_workers)]
        for t in threads:
            t.start()

    @property
    def generation(self):
        return self._gen

    # ----- control (main thread)
    def start(self, items, thumb_px):
        with self._cond:
            self._gen += 1
            self._meta_queue = collections.deque(items)
            self._thumb_queue = collections.deque(items)
            self._px = thumb_px
            self._total = len(items)
            self._meta_done = 0
            self._thumbs_done = 0
            self._pending_meta = {}
            self._cond.notify_all()
            return self._gen

    def cancel(self):
        self.start([], self._px)

    def requeue_thumbs(self, items, thumb_px):
        """Make thumbnails again (new size, or the photo changed)."""
        with self._cond:
            self._px = thumb_px
            ids = {id(i) for i in items}
            self._thumb_queue = collections.deque(
                [i for i in items] + [i for i in self._thumb_queue if id(i) not in ids])
            self._thumbs_done = max(0, self._total - len(self._thumb_queue))
            self._cond.notify_all()

    def prioritize(self, items):
        """Move these items to the front of the thumbnail queue."""
        with self._cond:
            if not self._thumb_queue:
                return
            wanted = {id(i) for i in items}
            front = [i for i in self._thumb_queue if id(i) in wanted]
            if not front:
                return
            rest = [i for i in self._thumb_queue if id(i) not in wanted]
            self._thumb_queue = collections.deque(front + rest)

    def busy(self):
        with self._cond:
            return bool(self._meta_queue or self._thumb_queue)

    # ----- delivery (main thread, via post)
    def _deliver_meta(self, gen, batch):
        if gen != self._gen:
            return
        self._on_meta(batch)

    THUMBS_PER_FLUSH = 40  # keeps each main-loop step short

    def _flush_thumbs(self):
        with self._cond:
            batch = self._outbox[:self.THUMBS_PER_FLUSH]
            del self._outbox[:self.THUMBS_PER_FLUSH]
            more = bool(self._outbox)
            if not more:
                self._flush_posted = False
            progress = (self._gen, self._meta_done, self._thumbs_done, self._total)
        for gen, item, pixbuf in batch:
            if gen == self._gen:
                self._on_thumb(item, pixbuf)
        self._deliver_progress(*progress)
        if more:
            self._post(self._flush_thumbs)

    def _deliver_progress(self, gen, meta_done, thumbs_done, total):
        if gen != self._gen:
            return
        self._on_progress(meta_done, thumbs_done, total)

    # ----- workers
    def _meta_worker(self):
        batch = []
        batch_gen = None
        last_post = time.monotonic()
        while True:
            with self._cond:
                while not self._meta_queue:
                    if batch:
                        break
                    self._cond.wait()
                if not self._meta_queue:
                    item = None
                else:
                    item = self._meta_queue.popleft()
                gen = self._gen
            if batch and (item is None or gen != batch_gen
                          or time.monotonic() - last_post > 0.15 or len(batch) >= 80):
                self._flush_meta(batch_gen, batch)
                batch = []
                last_post = time.monotonic()
            if item is None:
                continue
            batch_gen = gen
            serial = item.serial
            meta = self._pending_meta.get(id(item))
            if meta is None:
                meta = self._read_meta(item)
                with self._cond:
                    if gen == self._gen:
                        self._pending_meta[id(item)] = meta
            batch.append((item, meta, serial))

    def _flush_meta(self, gen, batch):
        with self._cond:
            if gen == self._gen:
                self._meta_done += len(batch)
            progress = (self._meta_done, self._thumbs_done, self._total)
        self._post(self._deliver_meta, gen, list(batch))
        self._post(self._deliver_progress, gen, *progress)

    def _thumb_worker(self):
        while True:
            with self._cond:
                while not self._thumb_queue:
                    self._cond.wait()
                item = self._thumb_queue.popleft()
                gen = self._gen
                px = self._px
                meta = item.meta or self._pending_meta.get(id(item))
            if meta is None:
                meta = self._read_meta(item)
                with self._cond:
                    if gen == self._gen:
                        self._pending_meta[id(item)] = meta
            try:
                pixbuf = self._make_thumb(item, meta, px)
            except Exception:
                pixbuf = None
            with self._cond:
                if gen == self._gen:
                    self._thumbs_done += 1
                self._outbox.append((gen, item, pixbuf))
                post = not self._flush_posted
                self._flush_posted = True
            if post:
                self._post(self._flush_thumbs)
