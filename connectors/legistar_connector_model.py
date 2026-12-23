"""Reference model of the Legistar connector's rules (ticket L328, Phase A).

This is a model of the stated rules, not the Kotlin connector. It maps a matter
to a civic record, pages through a list, retries and names each failure, all
over replies handed to it, so a test can run it on synthetic reply shapes. It
makes no network call, reads no environment setting, key or file, and uses only
the standard library. Nothing happens on import.

The rules are those of ``connectors/validate_legistar.py`` (ticket L323, with
the L358 time fix), read at commit 93babca, and the civic record schema of
ticket L327.
"""

import json
import re
import urllib.parse

ID_FIELD = "MatterId"
LINK_TEMPLATE = "{root}/{client}/matters/{source_id}"
MATTERS_RESOURCE = "matters"
SELECTION_FILTER = "MatterId gt 0"
SELECTION_ORDER = "MatterId asc"
# One reply is limited to 1000 responses (LEGISTAR_SOURCE_TERMS.md, Usage notes).
REPLY_LIMIT = 1000
MIN_PAUSE_SECONDS = 1.0
# The registry format allows at most 10 retries (legistar_registry_format.md).
RETRY_LIMIT = 10
ENTRY_KEYS = (
    "client",
    "api_root",
    "municipality",
    "authority",
    "access_method",
    "version",
    "owner",
    "health_policy",
)
TEXT_KEYS = ("municipality", "authority", "access_method", "version", "owner")
HEALTH_KEYS = (
    "pause_seconds",
    "max_retries",
    "timeout_seconds",
    "max_body_bytes",
    "page_size",
)
RETRIED_CLASSES = ("timeout", "network_error", "incomplete_response")
CLIENT_PATTERN = re.compile(r"^[a-z0-9]+\Z")


class ModelError(Exception):
    """A failure the rules name, with the HTTP status if there was one."""

    def __init__(self, failure_class, status=None):
        """Keep the failure class and the status."""
        super().__init__(failure_class)
        self.failure_class = failure_class
        self.status = status


def http_failure_class(status):
    """Name the failure class of an HTTP status other than 200."""
    return f"http_{status}"


def is_retryable(error):
    """Tell whether a failed request may be tried again.

    A timeout, a network error, an incomplete reply, HTTP 429 and any status of
    500 or more are retried. HTTP 401 and 403 never are.
    """
    if error.failure_class in RETRIED_CLASSES:
        return True
    status = error.status
    return status is not None and (status == 429 or status >= 500)


def iso_time(moment):
    """Format a UTC time to the second, as the civic record schema asks."""
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def is_positive_number(value):
    """Tell whether a value is a number above zero, and not a flag."""
    if isinstance(value, bool):
        return False
    return isinstance(value, (int, float)) and value > 0


def is_whole_number(value, least):
    """Tell whether a value is a whole number of at least ``least``."""
    return type(value) is int and value >= least


def check_entry(entry):
    """Raise ModelError unless a registry entry is complete and usable."""
    if not isinstance(entry, dict) or set(entry) != set(ENTRY_KEYS):
        raise ModelError("bad_entry")
    client = entry["client"]
    if not isinstance(client, str) or CLIENT_PATTERN.match(client) is None:
        raise ModelError("bad_entry")
    root = entry["api_root"]
    if not isinstance(root, str) or not root.startswith("https://"):
        raise ModelError("bad_entry")
    # page_url puts the slash after it.
    if root.endswith("/"):
        raise ModelError("bad_entry")
    for key in TEXT_KEYS:
        text = entry[key]
        if not isinstance(text, str) or not text.strip():
            raise ModelError("bad_entry")
    check_health(entry["health_policy"])


def check_health(health):
    """Raise ModelError unless a health policy is complete and usable."""
    if not isinstance(health, dict) or set(health) != set(HEALTH_KEYS):
        raise ModelError("bad_entry")
    pause = health["pause_seconds"]
    if not is_positive_number(pause) or pause < MIN_PAUSE_SECONDS:
        raise ModelError("bad_entry")
    if not is_positive_number(health["timeout_seconds"]):
        raise ModelError("bad_entry")
    retries = health["max_retries"]
    if not is_whole_number(retries, 0) or retries > RETRY_LIMIT:
        raise ModelError("bad_entry")
    if not is_whole_number(health["max_body_bytes"], 1):
        raise ModelError("bad_entry")
    size = health["page_size"]
    if not is_whole_number(size, 1) or size > REPLY_LIMIT:
        raise ModelError("bad_entry")


def parse_json(body):
    """Parse a reply body as UTF-8 JSON."""
    try:
        return json.loads(body.decode("utf-8-sig"))
    except (ValueError, RecursionError):
        raise ModelError("bad_data", 200) from None


def read_matter_id(matter):
    """Return the stable ID of one matter as text."""
    if not isinstance(matter, dict):
        raise ModelError("unexpected_shape", 200)
    if ID_FIELD not in matter:
        raise ModelError("missing_field", 200)
    value = matter[ID_FIELD]
    if type(value) is not int or value <= 0:
        raise ModelError("unexpected_shape", 200)
    return str(value)


def page_url(entry, top, skip):
    """Form the address of one page of the selected matters."""
    query = urllib.parse.urlencode(
        [
            ("$filter", SELECTION_FILTER),
            ("$orderby", SELECTION_ORDER),
            ("$top", str(top)),
            ("$skip", str(skip)),
        ],
        safe="$",
        quote_via=urllib.parse.quote,
    )
    root, client = entry["api_root"], entry["client"]
    return f"{root}/{client}/{MATTERS_RESOURCE}?{query}"


def map_matter(entry, matter, retrieved_at):
    """Map one matter to a civic record with the four observed fields.

    Every other field of the schema has no source yet, so it is left out. The
    key ``official_page_link`` is left out, not set empty.
    """
    source_id = read_matter_id(matter)
    link = LINK_TEMPLATE.format(
        root=entry["api_root"], client=entry["client"], source_id=source_id
    )
    return {
        "municipality": entry["municipality"],
        "source_id": source_id,
        "source_link": link,
        "retrieved_at": retrieved_at,
    }


class Replies:
    """Serve the canned replies of one case, in order, and note each call."""

    def __init__(self, replies):
        """Keep the replies and start with no call."""
        self._replies = list(replies)
        self.calls = []

    def __call__(self, url, timeout):
        """Return the next reply's body, or raise the failure it stands for."""
        self.calls.append((url, timeout))
        if not self._replies:
            raise RuntimeError("the case has no reply left")
        reply = self._replies.pop(0)
        if "error" in reply:
            raise ModelError(reply["error"])
        status = reply["status"]
        if status != 200:
            raise ModelError(http_failure_class(status), status)
        if "body_text" in reply:
            return reply["body_text"].encode("utf-8")
        return json.dumps(reply["body"]).encode("utf-8")


class Connector:
    """The connector's rules, run over a transport, a sleep and a clock."""

    def __init__(self, entry, transport, sleep, clock):
        """Check the entry and keep the parts the rules use."""
        check_entry(entry)
        self.entry = entry
        self._transport = transport
        self._sleep = sleep
        self._clock = clock
        self._started = False
        self.attempts = 0

    def fetch(self, url):
        """Return a reply body, retrying a retryable failure up to the limit."""
        health = self.entry["health_policy"]
        failures = 0
        while True:
            if self._started:
                self._sleep(health["pause_seconds"])
            self._started = True
            self.attempts += 1
            try:
                return self._transport(url, health["timeout_seconds"])
            except ModelError as error:
                if failures >= health["max_retries"] or not is_retryable(error):
                    raise
                failures += 1

    def collect(self, wanted):
        """Return at most ``wanted`` records, and the failure class.

        The failure class is None when every request succeeded and every matter
        passed every check. That holds with fewer than ``wanted`` records when
        an empty page shows the source has no more. An empty first page is the
        one such result with no records: the source answered with nothing (for
        ``wanted`` of at least 1). A failure class means the list is partial;
        the records found before the failure are returned with it.
        """
        size = self.entry["health_policy"]["page_size"]
        records = []
        seen = set()
        last_id = 0
        try:
            while len(records) < wanted:
                top = min(size, wanted - len(records))
                body = self.fetch(page_url(self.entry, top, len(records)))
                page = parse_json(body)
                retrieved_at = iso_time(self._clock())
                if not isinstance(page, list) or len(page) > top:
                    raise ModelError("unexpected_shape", 200)
                if not page:
                    break
                for matter in page:
                    record = map_matter(self.entry, matter, retrieved_at)
                    source_id = record["source_id"]
                    if source_id in seen:
                        raise ModelError("duplicate_ids", 200)
                    if int(source_id) <= last_id:
                        raise ModelError("order_violation", 200)
                    seen.add(source_id)
                    last_id = int(source_id)
                    records.append(record)
        except ModelError as error:
            return records, error.failure_class
        return records, None
