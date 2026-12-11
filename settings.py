from pydantic import  SecretStr, ValidationError
from models import Settings, TacacsServer, Secrets,  BorderPorts

from rich.panel import Panel
#from rich.table import Table
from pathlib import Path
import yaml, sys, os
from constants import console, BASE_DIR
from validation import parse_network_with_mask, parse_address, parse_int, parse_network, parse_str, parse_port_list
from dotenv import load_dotenv
from utils import fail



def load_secrets(): #:
    load_dotenv(BASE_DIR / '.env') 

    try: 
        return Secrets()
    except ValidationError as e:
        fail(f"load_secrets: Missing or invalid secrets: {', '.join(str(err['loc'][0]).upper() for err in e.errors())}")



def load_yaml(path: Path) -> dict:
    try:
        with path.open(encoding='utf-8') as f:
            data = yaml.safe_load(f)
    except FileNotFoundError as e:
        console.print(Panel(f"Invalid YAML in {path}: {e}", style="bold red", expand=False))
        sys.exit(1)
    
    if not isinstance(data, dict):
        console.print(Panel(f"{path} must contain a mapping at the top level", style="bold red", expand=False))
        sys.exit(1)
    
    return data







def parse_settings(path: Path) -> Settings:
    cfg = load_yaml(path)

    if cfg is None: sys.exit(1)




    #secrets = load_secrets()
    #if secrets is None: sys.exit(1)



        
    underlay_cfg = cfg.get('underlay') or {}
    p2p_core_cfg = cfg.get('p2p_core') or {}

    loopbacks_cfg = cfg.get('loopbacks') or {}
    loopbacks_cfg = cfg.get('loopbacks') or {}


    bgp_cfg = cfg.get('bgp') or {}
    ports_cfg = cfg.get('dc_ports') or {}
    borders_cfg = cfg.get('borders_ports') or {}
    core_cfg = cfg.get('core_ports') or {}

    underlay = parse_network_with_mask('underlay.network', underlay_cfg.get('network'), underlay_cfg.get('mask'))
    p2p_core = parse_network_with_mask('p2p_core.network', p2p_core_cfg.get('network'), p2p_core_cfg.get('mask'))

    loopback_pool = parse_network('loopbacks.underlay', loopbacks_cfg.get('underlay'))
    
    core_loopback_pool = parse_network('loopbacks.core', loopbacks_cfg.get('core'))



    asn = parse_int('bgp.asn', bgp_cfg.get('asn'), 64512, 65534)  # 16 bit private asns
    pod = parse_str('pod', cfg.get('pod'))


    leaf_ports = parse_port_list('ports.leaf', ports_cfg.get('leaf'))
    core_intra_ports = parse_port_list('core_ports.intra', core_cfg.get('intra'))

    first_spine_port = ports_cfg.get('first_spine')

    border_ports = BorderPorts(
        border=parse_port_list('borders_ports.border', borders_cfg.get('border')),
        core=parse_port_list('borders_ports.core', borders_cfg.get('core')),
    )


    b = len(border_ports.border)
    c = len(border_ports.core)

    if b != c:
        fail(f"parse_settings: borders_ports.border ({len(b)}) and borders_ports.core ({len(c)}) must have the same number of ports")



    if underlay[0].overlaps(loopback_pool):
        fail("parse_settings: underlay pool overlaps loopback pool")

    if underlay[0].overlaps(core_loopback_pool):
        fail("parse_settings: underlay pool overlaps core loopback pool")


    if underlay[0].overlaps(p2p_core[0]):
        fail("parse_settings: underlay pool overlaps p2p core pool")


    if p2p_core[0].overlaps(loopback_pool):
        fail("parse_settings: underlay pool overlaps loopback pool")

    if p2p_core[0].overlaps(core_loopback_pool):
        fail("parse_settings: underlay pool overlaps core loopback pool")



    if loopback_pool.overlaps(core_loopback_pool):
        fail("parse_settings: loopback pool overlaps core loopback pool")


    #if underlay is None or loopback_net is None or asn is None or pod is None: sys.exit(1)


    settings = Settings(
        underlay_pool=underlay[0], 
        underlay_mask=underlay[1],
        loopback_pool=loopback_pool,
        asn=asn,
        pod=pod,
        leaf_ports=leaf_ports,
        first_spine_port=first_spine_port,
        border_ports=border_ports,
        core_intra_ports=core_intra_ports,
        p2p_core_pool=p2p_core[0],
        p2p_core_mask=p2p_core[1],
        core_loopback_pool=core_loopback_pool

        #tacacs_host=tacacs_host,
        #tacacs_key=SecretStr(secrets.tacacs_key.get_secret_value())
    )

    load_secrets()

    # parse tacacs servers
    tacacs_servers = cfg.get('tacacs.servers')
    print(tacacs_servers)
    if tacacs_servers is not None:
        for server in tacacs_servers:
            parse_address(f'tacacs ({server['host']})', server['host'])

            key = os.getenv(server['key'])
            if key is None:
                console.print(Panel(f"tacacs ({server['host']}): missing key {server['key']} in {BASE_DIR / '.env'}", style="bold red", expand=False))
                sys.exit(1)
            settings.tacacs_servers.append(TacacsServer(
                host=server['host'],
                key=SecretStr(key)
            ))




    return settings


