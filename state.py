from constants import STATE_DIR
from pathlib import Path
from models import Settings, StateInfo, PendingLink, DeviceStatus
from settings import load_yaml
from utils import fail


import ipaddress, yaml


def state_path(pod_name: str) -> Path:
    
    STATE_DIR.mkdir(parents=True, exist_ok=True) 
    
    return STATE_DIR / f"state_{pod_name}.yaml"



def load_state(pod: str, 
        underlay_pool: ipaddress.IPv4Network | ipaddress.IPv6Network, 
        underlay_mask: int, 
        loopback_pool: ipaddress.IPv4Network | ipaddress.IPv6Network,
        core_pool: ipaddress.IPv4Network | ipaddress.IPv6Network, 
        core_mask: int,
        core_loopback_pool: ipaddress.IPv4Network | ipaddress.IPv6Network
        ) -> StateInfo:


    state_file = state_path(pod)
    
    
    if not state_file.is_file():
        return StateInfo()

    state = load_yaml(state_file)                       
    if state is None:
        fail(f"{state_file} is incorrect. Please check the format or delete it.")
     #   console.print(Panel(f"{state_file} is incorrect. Please check the format or delete it.", style="bold red", expand=False))
     #   sys.exit(1)

    return validate_state(state, pod, underlay_pool, underlay_mask, loopback_pool, core_pool, core_mask, core_loopback_pool)





def validate_state(
        state: dict, pod: str, 
        underlay_pool: ipaddress.IPv4Network | ipaddress.IPv6Network, 
        underlay_mask: int, 
        loopback_pool: ipaddress.IPv4Network | ipaddress.IPv6Network,
        core_pool: ipaddress.IPv4Network | ipaddress.IPv6Network, 
        core_mask: int,
        core_loopback_pool: ipaddress.IPv4Network | ipaddress.IPv6Network, 
        ) -> StateInfo:



    # example in state/state_my_port.yaml



    state_info = StateInfo()
    
    used_subnets = set()
    # links
    for key, value in (state.get('links') or {}).items():
        try:
            net = ipaddress.ip_network(value)
        except ValueError:
            fail(f"validate_state: link {key}: network for link subnets must be written in CIDR notation, for example 10.10.10.0/24")


        if net.version not in (underlay_pool.version, core_pool.version):
            fail(f"validate_state: link {key}: incorrect ip version")

        if net.version == underlay_pool.version and net.subnet_of(underlay_pool):
            if net.prefixlen != underlay_mask:
                fail(f"validate_state: underlay link {key}: prefix /{net.prefixlen} != /{underlay_mask}")
        elif net.version == core_pool.version and net.subnet_of(core_pool):
            if net.prefixlen != core_mask:
                fail(f"validate_state: core link {key}: prefix /{net.prefixlen} != /{core_mask}")
        else:
            fail(f"validate_state: link {key}: {net} is outside {str(underlay_pool)} and {str(core_pool)}")

        if net in used_subnets:
            fail(f"validate_state: link {key}: {net} overlaps another link")


        state_info.links[key] = net
        used_subnets.add(net)



    # pending links
    for key, value in (state.get('pending_links') or {}).items():
        try:
            net = ipaddress.ip_network(value['subnet'])
        except (ValueError, KeyError, TypeError):
            fail(f"validate_state: pending link {key}: 'subnet' is missing or not in CIDR notation, for example 10.10.10.0/31")



        if net.version not in (underlay_pool.version, core_pool.version):
            fail(f"validate_state: pending link {key}: incorrect ip version")

        if net.version == underlay_pool.version and net.subnet_of(underlay_pool):
            if net.prefixlen != underlay_mask:
                fail(f"validate_state: underlay pending link {key}: prefix /{net.prefixlen} != /{underlay_mask}")

        elif net.version == core_pool.version and net.subnet_of(core_pool):
            if net.prefixlen != core_mask:
                fail(f"validate_state: core pending link {key}: prefix /{net.prefixlen} != /{core_mask}")
        else:    
            fail(f"validate_state: pending link {key}: {net} is outside {underlay_pool} and {str(core_pool)}")

            

        if net in used_subnets:
            fail(f"validate_state: pending link {key}: {net} overlaps another link")
            

        devices = value.get('devices') or []
        applied = value.get('applied') or []

        if len(set(devices)) != 2:
            fail(f"validate_state: pending link {key}: devices quantity must be 2")
            

        if not set(applied) <= set(devices):

            fail(f"validate_state: pending link {key}: applied contains a device not in devices")


        state_info.pending_links[key] = PendingLink(subnet=net, devices=list(devices), applied=list(applied))
        used_subnets.add(net)

    

    # loopbacks
    for key, value in (state.get('loopbacks') or {}).items():
        try:
            net = ipaddress.ip_network(value)
        except ValueError:
            
            fail(f"validate_state: loopback {key}: network for loopbacks must be written in CIDR notation, for example 10.10.10.1/32")
            

        if net.version not in (loopback_pool.version, core_loopback_pool.version):
            fail(f"validate_state: loopback {key}: incorrect ip version")


        if not any(net.version == pool.version and net.subnet_of(pool) for pool in (loopback_pool, core_loopback_pool)):
            fail(f"validate_state: loopback {key}: {net} is outside {str(loopback_pool)} and {str(core_loopback_pool)}")



        if net.version == 4 and net.prefixlen != 32:
            fail(f"validate_state: loopback {key}: prefixlen must be 32")

          

        if net.version == 6 and net.prefixlen != 128:
            fail(f"validate_state: loopback {key}: prefixlen must be 128")
            

        if net.network_address in state_info.loopbacks.values():
            fail(f"validate_state: loopback {key}: {net} is already used")
            

        state_info.loopbacks[key] = net.network_address






    provisioned = state.get('provisioned') or {}

    if not isinstance(provisioned, dict):
        fail(f"validate_state: provisioned must be a mapping hostname -> status")
        

    try:
        state_info.provisioned = {h: DeviceStatus(v) for h, v in provisioned.items()}
    except ValueError as e:
        
        fail(f"validate_state: provisioned: {e}. Allowed: {[s.value for s in DeviceStatus]}")
        

    if pod != state.get('pod'):
        fail(f"validate_state: pod name mismatches")

    
    state_info.pod = pod

    pending_run = state.get('pending_run')
    if pending_run is not None:

        state_info.pending_run = pending_run


    


    return state_info




def save_state(settings: Settings, state_info: StateInfo):
    path = state_path(settings.pod)

    data = {
        'pod': settings.pod,
        'underlay_pool': str(settings.underlay_pool),
        'mask': settings.underlay_mask,
        'loopbacks_pool': str(settings.loopback_pool),
        'links': {k: str(v) for k, v in sorted(state_info.links.items())},
        'loopbacks': {k: f"{v}/{v.max_prefixlen}" for k, v in sorted(state_info.loopbacks.items())},
        'provisioned': {k: v.value for k, v in sorted(state_info.provisioned.items())},
        'pending_links': {
            k: {'subnet': str(v.subnet), 'devices': v.devices, 'applied': v.applied}
            for k, v in sorted(state_info.pending_links.items())
        },
    }

    if state_info.pending_run is not None:
        data['pending_run'] = state_info.pending_run

    with path.open('w', encoding='utf-8') as f:
        yaml.safe_dump(data, f, sort_keys=False, allow_unicode=True)


    return path