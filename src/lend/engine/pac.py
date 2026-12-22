"""The PAC file: a short script that tells the phone which sites go through this computer."""

import json
import re
from collections.abc import Sequence
from ipaddress import IPv4Network

# The phone's setup page loads this to see if its traffic really arrives. It exists nowhere else.
CHECK_HOST = "check.lend.invalid"

_LABEL = r"[a-z0-9_](?:[a-z0-9_-]{0,61}[a-z0-9_])?"
_SITE = re.compile(rf"(?=.{{1,253}}\Z){_LABEL}(?:\.{_LABEL})+")


def clean_site(text: str) -> str:
    """A site name as typed or pasted, reduced to its domain."""
    site = re.sub(r"^https?://", "", text.strip().lower())
    site = re.split(r"[/?#:]", site)[0].removeprefix("*.").removesuffix(".")
    if not _SITE.fullmatch(site):
        raise ValueError("That isn't a site name. Use one like example.com.")
    return site


def build_pac(
    mac_ip: str, mac_name: str, port: int, network: IPv4Network, sites: Sequence[str] | None
) -> str:
    """`sites` is the list to send through this computer, or None for everything."""
    via = json.dumps(f"PROXY {mac_ip}:{port}; PROXY {mac_name}:{port}; DIRECT")
    if sites is None:
        rule = f"return {via};"
    else:
        names = json.dumps([clean_site(s) for s in sites])
        rule = f"""var sites = {names};
  for (var i = 0; i < sites.length; i++)
    if (host === sites[i] || dnsDomainIs(host, "." + sites[i])) return {via};
  return "DIRECT";"""
    return f"""function FindProxyForURL(url, host) {{
  host = host.toLowerCase();
  if (host === "{CHECK_HOST}") return {via};
  if (isPlainHostName(host) || dnsDomainIs(host, ".local")) return "DIRECT";
  if (/^[0-9.]+$/.test(host) && isInNet(host, "{network.network_address}", "{network.netmask}"))
    return "DIRECT";
  {rule}
}}
"""
