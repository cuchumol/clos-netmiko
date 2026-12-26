from pydantic import  SecretStr, ValidationError
from models import Settings, TacacsServer, Secrets,  BorderPorts

from rich.panel import Panel
#from rich.table import Table
from pathlib import Path
import yaml, sys, os
from constants import BASE_DIR
from validation import parse_network_with_mask, parse_address, parse_int, parse_network, parse_str, parse_port_list
from dotenv import load_dotenv
from utils import fail

from itertools import combinations



def load_secrets(): #:
    load_dotenv(BASE_DIR / '.env') 

    try: 
        return Secrets()
    except ValidationError as e:
        fail(f"load_secrets: Missing or invalid secrets: {', '.join(str(err['loc'][0]).upper() for err in e.errors())}")



def load_yaml(path: Path) -> dict:

    if not path.exists() or not path.is_file():
        fail(f"load_yaml: file {str(path)} doesn't exist")

    try:
        with path.open(encoding='utf-8') as f:
            data = yaml.safe_load(f)
    except FileNotFoundError as e:

        fail(f"load_yaml: Invalid YAML in {path}: {e}")
    
    if not isinstance(data, dict):

        fail(f"load_yaml: {path} must contain a mapping at the top level")
        
    return data







def parse_settings(path: Path) -> Settings:
    
    cfg = load_yaml(path)


    underlay_cfg = cfg.get('underlay') or {}
    p2p_core_cfg = cfg.get('p2p_core') or {}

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



    # check if pools overlap each other
    pools = {
        'underlay': underlay[0],
        'p2p_core': p2p_core[0],
        'loopbacks.underlay': loopback_pool,
        'loopbacks.core': core_loopback_pool,
    }

    for (name_a, a), (name_b, b) in combinations(pools.items(), 2):
        if a.version == b.version and a.overlaps(b):
            fail(f"parse_settings: {name_a} ({a}) overlaps {name_b} ({b})")



    # check port duplicates
    if len(border_ports.border) != len(set(border_ports.border)):
        fail(f"parse_setting: there are duplicates in borders_ports.border. check {path.name}")

    if len(border_ports.core) != len(set(border_ports.core)):
        fail(f"parse_setting: there are duplicates in borders_ports.core. check {path.name}")

    #if len(border_ports.border) != len(border_ports.core):
    #    fail(f"parse_setting: len borders_ports.border must be equal borders_ports.core. check {path.name}")

    if len(leaf_ports) != len(set(leaf_ports)):
        fail(f"parse_setting: there are duplicates in dc_ports.leaf. check {path.name}")

    if len(core_intra_ports) != len(set(core_intra_ports)):
        fail(f"parse_setting: there are duplicates in core_ports.intra. check {path.name}")

    if len(leaf_ports) > 0 and (first_spine_port is None or first_spine_port == ""):         
        fail(f"parse_setting: you must specify dc_ports.first_spine when you use dc_ports.leaf. check {path.name}")



    # check port overlaps

    if set(border_ports.border) & set(leaf_ports):
        fail(f"parse_setting: borders_ports.border overlaps dc_ports.leaf. you must choose different set of ports. check {path.name}")
    

    if set(border_ports.core) & set(core_intra_ports):
         fail(f"parse_settings: borders_ports.core overlaps core_ports.intra. check {path.name}")
    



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
    tacacs_cfg = cfg.get('tacacs') or {}
    for server in tacacs_cfg.get('servers') or []:

        host = server.get('host')
        key_name = server.get('key')
        if not host or not key_name:
            fail(f"parse_settings: tacacs server needs host and key. check {path.name}")

        parse_address(f'tacacs ({host})', host)

        key = os.getenv(key_name)
        if not key:
            fail(f"parse_settings: tacacs ({host}): missing key {key_name} in {BASE_DIR / '.env'}")

        settings.tacacs_servers.append(TacacsServer(
            host=host,
            key=SecretStr(key)
        ))




    return settings


