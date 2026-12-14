"""Starts the Java VM that MPXJ runs in. A process can start the JVM only once."""
import threading

import jpype
import mpxj  # noqa: F401  (importing it puts the MPXJ jars on the classpath)

_lock = threading.Lock()


def ensure_started() -> None:
    with _lock:
        if not jpype.isJVMStarted():
            jpype.startJVM(convertStrings=False)


def attach_current_thread() -> None:
    """Attach a worker thread as a daemon so it never blocks JVM shutdown."""
    ensure_started()
    thread = jpype.JClass("java.lang.Thread")
    if not thread.isAttached():
        thread.attachAsDaemon()


def java_version() -> str | None:
    if not jpype.isJVMStarted():
        return None
    return str(jpype.JClass("java.lang.System").getProperty("java.version"))
