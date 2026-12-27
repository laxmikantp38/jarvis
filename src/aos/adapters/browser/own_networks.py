"""This computer's own internet addresses, which a page must not reach either.

With IPv6 every computer at home has an address that looks public, so his whole /64 is off
limits, not only this computer's own address in it.
"""

from __future__ import annotations

import ipaddress
import logging
import time

import psutil  # type: ignore[import-untyped,unused-ignore]

from aos.app.execution.browser_guard import Network, is_public

log = logging.getLogger(__name__)

KEEP_S = 10.0
_HOME_PREFIX = 64
_kept: list[tuple[float, tuple[Network, ...]]] = []


def own_networks() -> tuple[Network, ...]:
    """Read again every few seconds: IPv6 addresses change, and so does the network he is on."""
    if _kept and time.monotonic() - _kept[0][0] < KEEP_S:
        return _kept[0][1]
    found = _read()
    _kept[:] = [(time.monotonic(), found)]
    return found


def _read() -> tuple[Network, ...]:
    try:
        interfaces = psutil.net_if_addrs()
    except (psutil.Error, OSError):
        log.warning("could not read this computer's addresses", exc_info=True)
        return _kept[0][1] if _kept else ()
    found: dict[Network, None] = {}
    for given in (a.address for each in interfaces.values() for a in each):
        try:
            address = ipaddress.ip_address(given.split("%")[0])
        except ValueError:  # a hardware address
            continue
        if is_public(address):
            prefix = _HOME_PREFIX if address.version == 6 else address.max_prefixlen  # noqa: PLR2004
            found[ipaddress.ip_network((address, prefix), strict=False)] = None
    return tuple(found)
