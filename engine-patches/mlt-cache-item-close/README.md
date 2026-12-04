# mlt-cache-item-close: a frame's release no longer reads its freed cache item

**Where:** the MLT framework, `src/framework/mlt_cache.c` (`libmlt-7.dll` in `app\`, `lib/libmlt-7.so.7` on Linux),
MLT 7.41.0 at commit `63218a28`, after `mlt-cache-held-item` (0005).

## The problem

`mlt-cache-held-item` (0005) moves a decoder's cache item to the garbage list while frames still hold it, so those
frames release the old decoder when they go. Every frame holds its item as `avformat_cache`, released by
`mlt_cache_item_close(item)`:

    pthread_mutex_lock(&item->cache->mutex);
    cache_object_close(item->cache, item->object, item->data);
    pthread_mutex_unlock(&item->cache->mutex);

When the frame is the garbage item's last holder, `cache_object_close` frees the old decoder and then the item itself
(the garbage list owns it). The unlock then reads `item->cache` from freed memory. On Windows the freed block usually
keeps its old contents, so nothing showed and `check_cache_ref.py` passes. On Linux, glibc writes its free-list
pointer over a freed block's first field, which is `cache`: the unlock goes to a wrong address and the process ends
with a segmentation fault (`pthread_mutex_unlock` from `mlt_property_close` from `mlt_frame_close`, the kept frame's
release). The editor reaches it every time a frame kept on screen outlives its decoder's eviction (0005's case: every
close after the bridge's snapshot).

Stock MLT never frees an item a frame holds (it copies it to the garbage list and leaks the old decoder instead), so
the read is safe there; the read after free comes with 0005.

## The fix

`mlt_cache_item_close` keeps the item's cache in a local before releasing it, and locks and unlocks that.

## Proof (Linux, the T392 build of MLT 63218a28 with 0001-0006; this patch is 0007 in `release/source/mlt-patches/`)

`check_refs_linux.py cache_ref` (five cycles of a kept frame outliving its decoder's eviction, against the same
without the eviction; the counts are what the process keeps at the end):

| engine | evicted | without the eviction |
|---|---|---|
| without 0005 (stock cache) | +50 threads, +10 open files, +79 MB (FAIL) | 0, 0, +4.4 MB |
| 0005 alone | segmentation fault on the first kept frame's release (could not run) | 0, 0, +4.4 MB |
| 0005 and this patch | 0 threads, 0 files, +6.5 MB (PASS) | 0, 0, +4.4 MB |

## Proof (Windows, `libmlt-7.dll` `7322e551...` built 3 Dec 2026, MLT 63218a28 with 0004, 0005 and this patch)

With Windows' normal heap nothing shows on either engine (the freed block seems to keep its contents). Under the debug heap,
which overwrites freed blocks (a process started by a debugger), the same five cycles with the kept frame released
while its clip is still open (`tests/t471/fault_probe.py`, stacks in `tests/t471/fault-stacks.txt`):

| engine | evicted | without the eviction |
|---|---|---|
| 0004 and 0005 (`dadb18e4...`) | access violation on the first kept frame's release, with the Linux crash's stack | 5 cycles, no fault |
| 0004, 0005 and this patch | 5 cycles, no fault, 0 threads kept | 5 cycles, no fault |

`check_engine.py`: all eight checks pass on a copy of the app (`tests/t471/REPORT.md`).
