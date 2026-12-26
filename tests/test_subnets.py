import ipaddress
from utils import free_subnets
from models import Settings
import pytest



def make_settings() -> Settings:
    return Settings(
        pod="1",
        underlay_pool=ipaddress.ip_network("10.10.10.0/29"),
        underlay_mask=30,
        loopback_pool=ipaddress.ip_network("172.19.132.0/24"),
        asn=65000,
    )


def test_free_subnets_skips_used():
    used = {ipaddress.ip_network("10.10.10.0/30")}

    gen = free_subnets(make_settings(), used)

    assert str(next(gen)) == "10.10.10.4/30"


def test_free_subnets_exhausted():
    used = {ipaddress.ip_network("10.10.10.0/30"), ipaddress.ip_network("10.10.10.4/30")}

    assert list(free_subnets(make_settings(), used)) == []