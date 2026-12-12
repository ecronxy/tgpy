"""Cooperative scheduler for a single Serverless update.

The interpreter yields batches of SDK calls. The JS driver returns one completed
call at a time. Neither task continuations nor locks survive a new invocation.
"""

from _tg import run

_loop = None
ALL_COMPLETED = "ALL_COMPLETED"
FIRST_COMPLETED = "FIRST_COMPLETED"
FIRST_EXCEPTION = "FIRST_EXCEPTION"


class CancelledError(BaseException):
    pass


class InvalidStateError(Exception):
    pass


class QueueEmpty(Exception):
    pass


class QueueFull(Exception):
    pass


class Future:
    def __init__(self):
        self._done = False
        self._value = None
        self._error = None
        self._callbacks = []

    def done(self):
        return self._done

    def cancelled(self):
        return isinstance(self._error, CancelledError)

    def cancel(self, msg=None):
        if self.done():
            return False
        self.set_exception(CancelledError(msg))
        return True

    def result(self):
        if not self._done:
            raise InvalidStateError("not finished")
        if self._error is not None:
            raise self._error
        return self._value

    def exception(self):
        if not self._done:
            raise InvalidStateError("not finished")
        if self.cancelled():
            raise self._error
        return self._error

    def set_result(self, value):
        self._finish(value, None)

    def set_exception(self, error):
        self._finish(None, error)

    def _finish(self, value, error):
        if self._done:
            raise InvalidStateError("already finished")
        self._value, self._error, self._done = value, error, True
        callbacks, self._callbacks = self._callbacks, []
        for callback in callbacks:
            callback(self)

    def add_done_callback(self, callback):
        if self.done():
            callback(self)
        else:
            self._callbacks.append(callback)

    def remove_done_callback(self, callback):
        n = len(self._callbacks)
        self._callbacks = [f for f in self._callbacks if f != callback]
        return n - len(self._callbacks)

    def __iter__(self):
        if not self._done:
            yield self
        return self.result()

    __await__ = __iter__


class Task(Future):
    def __init__(self, coro, *, name=None):
        super().__init__()
        self.coro = coro
        self._name = name or "Task-" + str(get_running_loop().next_id())
        self.waiting = None
        self.cancel_error = None
        self.reply = None
        self.queued = False
        _loop.tasks.add(self)
        self._wake()

    def get_name(self):
        return self._name

    def set_name(self, name):
        self._name = str(name)

    def get_coro(self):
        return self.coro

    def _wake(self, future=None):
        if self.done() or self.queued:
            return
        self.queued = True
        self.waiting = None
        _loop.ready.append(self)

    def cancel(self, msg=None):
        if self.done():
            return False
        self.cancel_error = CancelledError(msg)
        if self.waiting is not None:
            self.waiting.cancel()
        self._wake()
        return True

    def _advance(self):
        self.queued = False
        try:
            if self.cancel_error:
                error, self.cancel_error = self.cancel_error, None
                op = self.coro.throw(error)
            else:
                reply, self.reply = self.reply, None
                op = self.coro.send(reply)
        except StopIteration as stop:
            _loop.tasks.discard(self)
            self.set_result(stop.args[0] if stop.args else None)
            return
        except BaseException as error:
            _loop.tasks.discard(self)
            self.set_exception(error)
            return
        if op is None:
            self._wake()
        elif isinstance(op, Future):
            if op is self:
                raise RuntimeError("task cannot await itself")
            self.waiting = op
            op.add_done_callback(self._wake)
        elif isinstance(op, list) and len(op) == 2:
            ident = _loop.next_id()
            _loop.pending[ident] = self
            _loop.out.append([ident, op[0], op[1]])
        else:
            raise RuntimeError("unsupported awaitable")


class _Loop:
    def __init__(self):
        self.ready, self.tasks = [], set()
        self.pending, self.out = {}, []
        self.current = None
        self.seq = 0

    def next_id(self):
        self.seq += 1
        return self.seq

    def create_future(self):
        return Future()

    def create_task(self, coro, *, name=None):
        return create_task(coro, name=name)

    def drive(self, coro):
        root = Task(coro)
        steps = 0
        while True:
            while self.ready:
                steps += 1
                if steps > 10000:
                    raise RuntimeError("asyncio step budget exceeded")
                self.current = self.ready.pop(0)
                self.current._advance()
                self.current = None
                if root.done():
                    if self.tasks:
                        for task in list(self.tasks):
                            task.cancel()
                        if root._error is not None:
                            raise root._error
                        raise RuntimeError(
                            "pending background tasks at end of update; await them before returning"
                        )
                    return root.result()
                if self.out and (not self.ready or steps % 32 == 0):
                    break
            if not self.pending and not self.ready:
                raise RuntimeError(
                    "asyncio deadlock: no runnable task or pending SDK call"
                )
            batch, self.out = self.out, []
            reply = yield [batch, bool(self.ready)]
            if reply is not None:
                task = self.pending.pop(reply[0])
                if not task.done():
                    task.reply = reply[1]
                    task._wake()


def _drive(coro):
    global _loop
    _loop = _Loop()
    return _loop.drive(coro)


def get_running_loop():
    if _loop is None:
        raise RuntimeError("no running loop")
    return _loop


get_event_loop = get_running_loop


def current_task():
    return get_running_loop().current


def all_tasks():
    return set(get_running_loop().tasks)


async def _await_object(awaitable):
    return await awaitable


def create_task(coro, *, name=None):
    if not hasattr(coro, "send"):
        coro = _await_object(coro)
    return Task(coro, name=name)


def ensure_future(aw):
    return aw if isinstance(aw, Future) else create_task(aw)


def sleep(delay, result=None):
    if delay > 0:
        raise RuntimeError(
            "positive asyncio.sleep requires timers unavailable in Telegram Serverless"
        )
    yield None
    return result


async def wait(fs, *, timeout=None, return_when=ALL_COMPLETED):
    if timeout is not None:
        raise RuntimeError("asyncio.wait timeout requires a timer")
    tasks = set(fs)
    if not tasks or return_when not in (
        ALL_COMPLETED,
        FIRST_COMPLETED,
        FIRST_EXCEPTION,
    ):
        raise ValueError("invalid wait arguments")
    signal = Future()
    left = set(tasks)

    def finished(t):
        left.discard(t)
        if signal.done():
            return
        if (
            not left
            or return_when == FIRST_COMPLETED
            or (
                return_when == FIRST_EXCEPTION
                and not t.cancelled()
                and t.exception() is not None
            )
        ):
            signal.set_result(True)

    try:
        for t in tasks:
            t.add_done_callback(finished)
        await signal
    finally:
        for t in left:
            t.remove_done_callback(finished)
    return tasks - left, left


async def _collect(tasks, errors):
    if not tasks:
        return []
    try:
        await wait(tasks, return_when=ALL_COMPLETED if errors else FIRST_EXCEPTION)
    except CancelledError:
        for t in tasks:
            t.cancel()
        raise
    if not errors:
        for task in tasks:
            if task.done() and task._error is not None:
                raise task._error
    return [t._error if t._error is not None else t.result() for t in tasks]


def gather(*aws, return_exceptions=False):
    unique = {}
    jobs = []
    for aw in aws:
        if aw not in unique:
            unique[aw] = ensure_future(aw)
        jobs.append(unique[aw])
    return create_task(_collect(jobs, return_exceptions))


async def wait_for(aw, timeout):
    if timeout is not None:
        raise RuntimeError("asyncio.wait_for timeout requires a timer")
    return await aw


class Event:
    def __init__(self):
        self._set = False
        self._waiters = []

    def set(self):
        self._set = True
        waiters, self._waiters = self._waiters, []
        for w in waiters:
            if not w.done():
                w.set_result(True)

    def clear(self):
        self._set = False

    def is_set(self):
        return self._set

    async def wait(self):
        if self._set:
            return True
        waiter = Future()
        self._waiters.append(waiter)
        try:
            return await waiter
        finally:
            if waiter in self._waiters:
                self._waiters.remove(waiter)


class Semaphore:
    def __init__(self, value=1):
        if value < 0:
            raise ValueError("negative semaphore")
        self._value = value
        self._waiters = []

    def locked(self):
        return self._value == 0

    async def acquire(self):
        if self._value:
            self._value -= 1
            return True
        waiter = Future()
        self._waiters.append(waiter)
        try:
            return await waiter
        except CancelledError:
            if not waiter.cancelled():
                self.release()
            raise
        finally:
            if waiter in self._waiters:
                self._waiters.remove(waiter)

    def release(self):
        while self._waiters:
            w = self._waiters.pop(0)
            if not w.done():
                w.set_result(True)
                return
        self._value += 1

    async def __aenter__(self):
        await self.acquire()

    async def __aexit__(self, *args):
        self.release()


class BoundedSemaphore(Semaphore):
    def __init__(self, value=1):
        super().__init__(value)
        self.limit = value

    def release(self):
        if self._value >= self.limit:
            raise ValueError("released too many times")
        super().release()


class Lock(BoundedSemaphore):
    def __init__(self):
        super().__init__(1)

    def release(self):
        if not self.locked():
            raise RuntimeError("lock is not acquired")
        super().release()


class Queue:
    def __init__(self, maxsize=0):
        self.maxsize = maxsize
        self.items = []
        self.unfinished = 0
        self.not_empty = Event()
        self.not_full = Event()
        self.not_full.set()
        self.finished = Event()
        self.finished.set()

    def qsize(self):
        return len(self.items)

    def empty(self):
        return not self.items

    def full(self):
        return self.maxsize > 0 and self.qsize() >= self.maxsize

    async def put(self, item):
        while self.full():
            await self.not_full.wait()
        self.put_nowait(item)

    def put_nowait(self, item):
        if self.full():
            raise QueueFull()
        self.items.append(item)
        self.unfinished += 1
        self.finished.clear()
        self.not_empty.set()
        if self.full():
            self.not_full.clear()

    async def get(self):
        while self.empty():
            await self.not_empty.wait()
        return self.get_nowait()

    def get_nowait(self):
        if self.empty():
            raise QueueEmpty()
        item = self.items.pop(0)
        self.not_full.set()
        if self.empty():
            self.not_empty.clear()
        return item

    def task_done(self):
        if not self.unfinished:
            raise ValueError("too many task_done calls")
        self.unfinished -= 1
        if not self.unfinished:
            self.finished.set()

    async def join(self):
        await self.finished.wait()


def shield(aw):
    task = ensure_future(aw)
    protected = Future()

    def finish(inner):
        if not protected.done():
            protected._finish(inner._value, inner._error)

    task.add_done_callback(finish)
    return protected


def as_completed(aws, *, timeout=None):
    if timeout is not None:
        raise RuntimeError("as_completed timeout requires a timer")
    tasks = [ensure_future(aw) for aw in set(aws)]
    queue = Queue()
    for task in tasks:
        task.add_done_callback(queue.put_nowait)

    async def take():
        return (await queue.get()).result()

    for task in tasks:
        yield take()


class TaskGroup:
    """One scope, cancelling siblings on error. Propagates the first failure."""

    def __init__(self):
        self.tasks = []
        self.entered = False
        self.error = None

    async def __aenter__(self):
        if self.entered:
            raise RuntimeError("already entered")
        self.entered = True
        self.parent = current_task()
        self.closing = False
        return self

    def create_task(self, coro, *, name=None):
        if not self.entered or self.closing:
            raise RuntimeError("inactive TaskGroup")
        task = create_task(coro, name=name)
        self.tasks.append(task)
        task.add_done_callback(self._finished)
        return task

    def _finished(self, task):
        if not task.cancelled() and task.exception() is not None and self.error is None:
            self.error = task.exception()
            for other in self.tasks:
                if not other.done():
                    other.cancel()
            if not self.closing:
                self.parent.cancel()

    async def __aexit__(self, typ, error, tb):
        self.closing = True
        if typ is not None:
            for task in self.tasks:
                task.cancel()
        if self.tasks:
            try:
                await wait(self.tasks)
            except CancelledError:
                for task in self.tasks:
                    task.cancel()
                await wait(self.tasks)
                raise
        if self.error is not None:
            raise self.error


class Condition:
    def __init__(self, lock=None):
        self._lock = lock or Lock()
        self.acquire = self._lock.acquire
        self.release = self._lock.release
        self.locked = self._lock.locked
        self._waiters = []

    async def __aenter__(self):
        await self.acquire()

    async def __aexit__(self, *args):
        self.release()

    async def wait(self):
        if not self.locked():
            raise RuntimeError("unlocked condition")
        w = Future()
        self._waiters.append(w)
        self.release()
        try:
            return await w
        finally:
            self._waiters.remove(w)
            await self.acquire()

    async def wait_for(self, predicate):
        value = predicate()
        while not value:
            await self.wait()
            value = predicate()
        return value

    def notify(self, n=1):
        if not self.locked():
            raise RuntimeError("unlocked condition")
        for waiter in self._waiters:
            if n <= 0:
                break
            if not waiter.done():
                waiter.set_result(True)
                n -= 1

    def notify_all(self):
        self.notify(len(self._waiters))
