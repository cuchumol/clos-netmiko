from models import Settings
import ipaddress
from constants import console
from rich.panel import Panel
from sys import exit
from typing import NoReturn
from collections.abc import Iterator




def free_subnets(pool: ipaddress.IPv4Network | ipaddress.IPv6Network, mask: int, 
                 used_subnets: set[ipaddress.IPv6Network | ipaddress.IPv4Network]) -> Iterator[ipaddress.IPv4Network | ipaddress.IPv6Network]:
    for net in pool.subnets(new_prefix=mask):
        if not any(net.version == u.version and net.overlaps(u) for u in used_subnets):
            yield net


def free_loopbacks(pool: ipaddress.IPv4Network | ipaddress.IPv6Network, used_loopbacks: set[ipaddress.IPv6Address | ipaddress.IPv4Address]):
    for ip in pool.hosts():
        if ip not in used_loopbacks:
            yield ip


def fail(msg: str) -> NoReturn:
    console.print(Panel(msg, style="bold red", expand=False))
    exit(1)



def generate_description(hostname: str, port: str) -> str:
    return f"__{hostname}_____{port}__"