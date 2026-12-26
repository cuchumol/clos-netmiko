from dataclasses import dataclass, field
from enum import StrEnum
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import SecretStr
from constants import BASE_DIR
import ipaddress
from pathlib import Path


@dataclass
class TacacsServer:
    host: str
    key: SecretStr



@dataclass(frozen=True)
class BorderPorts:
    border: tuple[str, ...] = field(default_factory=tuple)
    core: tuple[str, ...] = field(default_factory=tuple)    




@dataclass
class Settings:
    pod: str
    
    underlay_pool: ipaddress.IPv4Network | ipaddress.IPv6Network
    underlay_mask: int

    p2p_core_pool: ipaddress.IPv4Network | ipaddress.IPv6Network
    p2p_core_mask: int

    loopback_pool: ipaddress.IPv4Network | ipaddress.IPv6Network
    core_loopback_pool: ipaddress.IPv4Network | ipaddress.IPv6Network
    
    
    asn: int | None
    tacacs_servers: list[TacacsServer] = field(default_factory=list)

    leaf_ports: tuple[str, ...] = field(default_factory=tuple)
    first_spine_port: str | None = None

    border_ports: BorderPorts = field(default_factory=BorderPorts)
    core_intra_ports: tuple[str, ...] = field(default_factory=tuple)






class Secrets(BaseSettings): # from .env
    device_user: str
    device_password: str = field(repr=False)
   # scp_user: str
   
   # scp_password: str = field(repr=False)
    device_secret: str = field(repr=False)
   # scp_host: str



    model_config = SettingsConfigDict (
        env_file=BASE_DIR / '.env',
        env_file_encoding='utf-8',
        extra='ignore'
    )






class DeviceStatus(StrEnum):
    NEW = 'new'
    PROVISIONED = 'provisioned'
    FAIL_UPDATED = 'fail_updated'
    UPDATED = 'updated'
    FAIL_PROVISIONED = 'fail_provisioned'





@dataclass
class PendingLink:
    subnet: ipaddress.IPv4Network | ipaddress.IPv6Network
    devices: list[str] = field(default_factory=list) # (hostname1, hostname2)
    applied: list[str] = field(default_factory=list)   


@dataclass
class StateInfo:
    pod: str = ''
    links: dict[str, ipaddress.IPv4Network| ipaddress.IPv6Network] = field(default_factory=dict)
    loopbacks: dict[str, ipaddress.IPv4Address | ipaddress.IPv6Address] = field(default_factory=dict)
    provisioned: dict[str, DeviceStatus] = field(default_factory=dict)

    pending_links: dict[str, PendingLink] = field(default_factory=dict)
    pending_run: str | None = None



    def is_empty(self):
        return len(self.provisioned) > 0



class Role(StrEnum):
    SPINE='Spine'
    LEAF='Leaf'
    BRDR='BRDR'
    CORE='Core'

    @classmethod
    def _missing_(cls, value):
        if isinstance(value, str):
            normalized = value.strip().casefold()

            for member in cls:
                if member.value.casefold() == normalized:
                    return member


        return None


@dataclass
class Interface:
    name: str
    ip: str
    version: int
    description: str
    mask: int
    dotted_mask: str


@dataclass 
class Device:
    hostname: str
    mgmt_ip: str
    role: Role 
    vendor: str
    loopback: Interface | None = None
    interfaces: list[Interface] = field(default_factory=list)
    ospf_ips: list[str] = field(default_factory=list)


@dataclass
class DeployResult:
    hostname: str
    status: bool # for config
    needs_reboot: bool = False
    license_status: bool = False # for license


@dataclass
class DeviceLicense:
    vendor: str
    vrf: str | None = None


@dataclass
class ManifestDevice:
    mgmt_ip: str
    vendor: str
    config: Path
    status: DeviceStatus

@dataclass
class Manifest:
    pod: str
    devices: dict[str, ManifestDevice] = field(default_factory=dict)