"""Tiny helpers for the owner's home connection, which drops for minutes at a time (seen 2026-12-05).

A batch fetch must treat "the PC is offline" as a pause, not as a broken clip: a clip that fails is marked used for
good, and a queue push that fails loses the moments made since the last push.
"""
import re
import socket
import time


def online(host="www.youtube.com"):
    try:
        socket.getaddrinfo(host, 443)
        return True
    except OSError:
        return False


def network_error(err):
    return bool(re.search(r"getaddrinfo|Failed to resolve|timed out|Connection (reset|aborted|refused)|"
                          r"Network is unreachable|RemoteDisconnected|IncompleteRead|HTTP 408|"
                          r"remote end hung up|Could not resolve host", err or ""))


def wait_for_internet(host="www.youtube.com", limit_s=1800):
    """True once `host` resolves again (checked every 30 s), False after limit_s offline."""
    waited = 0
    while not online(host):
        if waited >= limit_s:
            print(f"still offline after {limit_s // 60} min - giving up", flush=True)
            return False
        if waited == 0:
            print("offline - waiting for the internet to come back", flush=True)
        time.sleep(30)
        waited += 30
    time.sleep(10)                               # let the connection settle before retrying
    return True
