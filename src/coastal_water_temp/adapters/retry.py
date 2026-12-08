"""Retry for transient failures: HTTP 5xx answers and dropped or timed-out connections."""
import time

import requests


def with_retry(call, pauses):
    """Call `call()` (which returns an HTTP response), retrying after each pause in `pauses`.

    A 5xx answer, a connection error or a timeout is retried; after the last retry a 5xx response
    is returned (the caller raises its usual error) and a connection error is raised. Any other
    answer, including 403, 404 and 429, is returned at once.
    """
    for pause in (*pauses, None):
        try:
            resp = call()
        except (requests.ConnectionError, requests.Timeout):
            if pause is None:
                raise
        else:
            if resp.status_code < 500 or pause is None:
                return resp
        time.sleep(pause)
