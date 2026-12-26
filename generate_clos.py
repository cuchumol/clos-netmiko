import pandas as pd, re
import ipaddress, argparse
from pathlib import Path
from models import Interface, Device, Role, Settings, PendingLink, DeviceStatus, Manifest, ManifestDevice, StateInfo

from jinja2 import Environment, FileSystemLoader,StrictUndefined
from manifest import load_manifest

from rich.panel import Panel
from rich.markup import escape
from collections.abc import Iterator



from validation import *
from constants import *
from settings import parse_settings
from utils import free_subnets, free_loopbacks, fail, generate_description
from state import load_state, save_state, state_path
from deploy_cli import print_summary, ddeploy

from manifest import save_manifest

env = Environment(
    loader=FileSystemLoader(BASE_DIR / 'templates'),
    trim_blocks=True,
    lstrip_blocks=True,
    undefined=StrictUndefined
)




def mark_link_applied(hostname: str, state_info: StateInfo) -> None:
    for link, info in list(state_info.pending_links.items()):
        if hostname in info.devices and hostname not in info.applied:
            info.applied.append(hostname)

            if len(info.applied) == 2:
                state_info.links[link] = info.subnet
                del state_info.pending_links[link]




def prepare_inputs(sheets: dict[str, pd.DataFrame], settings: Settings) -> tuple[pd.DataFrame, pd.DataFrame]:
    
    #devices = sheets['devices'].drop_duplicates().sort_values(by=['role', 'mgmt ip'], ascending=[False, True]).reset_index(drop=True)
    devices = sheets['devices'].drop_duplicates().assign(
        _order=lambda d: d['role'].map({Role.SPINE: 0, Role.BRDR: 1, Role.LEAF: 2, Role.CORE: 3}), 
        _ip=lambda d: d['mgmt ip'].map(lambda x: ipaddress.ip_address(str(x).strip()))).sort_values(by=['_order', '_ip']).drop(
                                                             columns=['_order', '_ip']).reset_index(drop=True)


    if validate_devices(devices):
        fail("prepare_inputs: Excel table is not correct.")


    needed = len(devices)
    net = ipaddress.ip_network(settings.loopback_pool)
    available = net.num_addresses - (2 if net.version == 4 and net.prefixlen < 31 else 0)
    if needed > available:
        fail(f"prepare_inputs: Range {settings.loopback_pool} is too small: need {needed}, have {available}.")

    #if 'topology' in sheets:
        #topology = sheets['topology'].drop_duplicates()
    #elif len(settings.leaf_ports) > 0 and settings.first_spine_port is not None:

    console.print("[yellow]Sheet 'topology' not found, generating links from settings.yaml (ports).[/]")

    spines = devices.loc[devices['role'] == Role.SPINE, 'hostname'].tolist()
    leafs = devices.loc[(devices['role'] == Role.LEAF) | (devices['role'] == Role.BRDR), 'hostname'].tolist()
    cores = devices.loc[devices['role'] == Role.CORE, 'hostname'].tolist()
    brdrs = devices.loc[devices['role'] == Role.BRDR, 'hostname'].tolist()


    if len(settings.leaf_ports) < len(spines):
        fail(f"prepare_inputs: need {len(spines)} dc_ports.leaf, have {len(settings.leaf_ports)}")

    if len(settings.border_ports.border) < len(cores):
        fail(f"prepare_inputs: not enough borders_ports.border for all core switches. add {len(cores) - len(settings.border_ports.border)} pors for borders_ports.border")

    if len(settings.border_ports.core) < len(brdrs):
        fail(f"prepare_inputs: not enough borders_ports.core for all border switches. add {len(brdrs) - len(settings.border_ports.core)} pors for borders_ports.core")


    if settings.core_intra_ports and len(cores) != 2:
        fail(f"prepare_inputs: core_ports.intra requires exactly 2 cores, found {len(cores)}")



    if not spines or not leafs:
        fail("prepare_inputs: cannot generate topology, need at least one spine and one leaf in devices sheet.")

    rows = []

    if '/' in settings.first_spine_port:

        port = settings.first_spine_port.rpartition('/') 
    else:
        port_name, port = re.match(r'^(.*?)(\d+)$', settings.first_spine_port).groups()
            
    for si, spine in enumerate(spines):
        offset = 0

        for leaf in leafs:
            rows.append({
                'Device 1': leaf,
                'Port 1': settings.leaf_ports[si],
                'Device 2': spine,
                'Port 2': f"{port[0]}/{int(port[2]) + offset}" if '/' in settings.first_spine_port else f"{port_name}{int(port) + offset}",
            })

            offset += 1

    if len(settings.border_ports.border) > 0:
        for ci, core in enumerate(cores):

            for bi, brdr in enumerate(brdrs):
                rows.append({
                    'Device 1': core,
                    'Port 1': settings.border_ports.core[bi],
                    'Device 2': brdr,
                    'Port 2': settings.border_ports.border[ci],
            
                })

    for port in settings.core_intra_ports:
        rows.append({
            'Device 1': cores[0],
            'Port 1': port,
            'Device 2': cores[1],
            'Port 2': port               
        })
        
    topology = pd.DataFrame(rows)
    with pd.option_context('display.max_rows', None, 'display.max_columns', None, 'display.width', None, 'display.max_colwidth', None):
        print('\n', topology, '\n\n')
    #else:
    #    fail("prepare_inputs: no 'topology' sheet in Excel and no ports.leaf / ports.first_spine in settings.")
    
    topology[['IP Device 1',  'IP Device 2', 'Description Device 1', 'Description Device 2']] = None
    devices['loopback ip'] = None

    return (devices, topology)




def resume_pending_run(state_info: StateInfo, settings: Settings) -> bool:

    config_dir = CONFIG_DIR / f"{state_info.pod}/{state_info.pending_run}"
    previous_manifest = load_manifest(config_dir)


    print_summary(previous_manifest, state_info)
    answer = console.input("[bold cyan]Deploy? (Y/N)[/]   ")
    
    if answer.strip().lower() == 'y': 
    
    
        deployed_devices = ddeploy(previous_manifest.devices, config_dir)


        for hostname, device in previous_manifest.devices.items():
            if hostname not in deployed_devices.keys():
                state_info.provisioned[hostname] = DeviceStatus.PROVISIONED
                mark_link_applied(hostname, state_info)


        previous_manifest.devices = deployed_devices
        save_manifest(config_dir, previous_manifest)



        if len(deployed_devices) >  0:
            console.print(f"[red]There are unfinished tasks:[/] {state_info.pending_run}. Cannot continue.")

            save_state(settings, state_info)

            return False


        state_info.pending_run = None
        save_state(settings, state_info)
        return True
    
    else:
        console.print("[orange1]Deploy cancelled.[/]")
        return False





def render_configs(state_info: StateInfo, config_devices: dict[str, Device], 
                   settings: Settings, bgp_spine_neighbors: list[str], bgp_leaves_neighbors: list[str],  out_dir: Path) -> tuple[Manifest, int]:
    manifest = Manifest(pod=state_info.pod)


    overall_tasks = 0
    for device in config_devices.values():

        status =  state_info.provisioned.get(device.hostname)
        if status == DeviceStatus.NEW:
            template_name = f"{device.vendor}/full.j2"
        elif status == DeviceStatus.UPDATED:
            template_name = f"{device.vendor}/links.j2"
        elif status == DeviceStatus.PROVISIONED:
           # del config_devices[device.hostname]
            continue
        else:
            fail(f"render_configs: Incorrect status {status} for {device.hostname}. Check state file for {settings.pod}")



        text = env.get_template(template_name).render(
                            device=device, 
                            settings=settings,
                            bgp_peer_group='LEAF' if device.role == Role.SPINE else 'SPINE',
                            bgp_neighbors=bgp_spine_neighbors if device.role == Role.SPINE else bgp_leaves_neighbors,
                            bgp_listen_range=settings.loopback_pool
                        )

        manifest.devices[device.hostname] = ManifestDevice(
            mgmt_ip=device.mgmt_ip,
            vendor=device.vendor,
            config=f"{device.hostname}.cfg",
            status=status
        )

        (out_dir / f"{device.hostname}.cfg").write_text(text, encoding='utf-8')
        overall_tasks += 1

    return (manifest, overall_tasks)




def run_deploy(manifest: Manifest, state_info: StateInfo, out_dir: Path) -> None:    
    
    print_summary(manifest, state_info)
    answer = console.input("[bold cyan]Deploy? (Y/N)[/]   ")
    if answer.strip().lower() == 'y': 
        manifest.devices = ddeploy(manifest.devices, out_dir) #(config_devices, state_info, out_dir)



        state_info.pending_run = None if len(manifest.devices) == 0 else CURRENT_TIME

        updated_statuses = {DeviceStatus.NEW, DeviceStatus.UPDATED}


            # update state.yaml

        for hostname, status in list(state_info.provisioned.items()):
            if status in updated_statuses:
                if hostname not in manifest.devices.keys():
                    # provisioned devices
                    state_info.provisioned[hostname] =  DeviceStatus.PROVISIONED
                    mark_link_applied(hostname, state_info)

                else:
                    # unprovisioned devices
                    state_info.provisioned[hostname] = manifest.devices[hostname].status



        #save_state(settings, state_info)
    else:
        console.print("[orange1]Deploy cancelled.[/] Configs are saved, nothing was uploaded to devices.")



def build_port_index(state_info: StateInfo) -> dict[str, str]:
    idx = {}
    for link in (*state_info.links, *state_info.pending_links):
        for interface in link.split('|'):
            if interface in idx:

                fail(f"build_port_index: State is inconsistent: {interface} is used in both {idx[interface]} and {link}")
                
            idx[interface] = link

    return idx




def define_ips(topology: pd.DataFrame, 
               hostname: str, roles: dict[str, str], 
               state_info: StateInfo, list_used_interfaces: dict[str, str],
               subnets: Iterator[ipaddress.IPv4Network | ipaddress.IPv6Network],
               settings: Settings, used_subnets: set[ipaddress.IPv4Network | ipaddress.IPv6Network],
                config_devices: dict[str, Device], # interfaces_rows: list[dict],
               topology_with_ips: list[dict]
               ) -> None:

    res = topology[(topology['Device 1'] == hostname) | (topology['Device 2'] == hostname)]

    key = pd.Series(
        [tuple(sorted([(device_1, port_1), (device_2, port_2)])) for device_1, port_1, device_2, port_2 in res[['Device 1', 'Port 1', 'Device 2', 'Port 2']].itertuples(index=False)],
        index=res.index   
    )

    res = res[~key.duplicated()].copy()
    
    valid = [] # indexes of new links 


    
    for i, res_i in res.iterrows():

        if res_i['Device 1'] not in roles:
            console.print(f'[orange1]Cannot add link {res_i['Device 1']} <-> {res_i['Device 2']} : {res_i['Device 1']} is not in devices sheet.[/]')
            continue
        if res_i['Device 2'] not in roles:
            console.print(f'[orange1]Cannot add link {res_i['Device 1']} <-> {res_i['Device 2']} : {res_i['Device 2']} is not in devices sheet.[/]')
            continue
        
        remote = res_i['Device 1'] if res_i['Device 2'] == hostname else res_i['Device 2']

        if roles.get(remote) == Role.SPINE:
            console.print(f"[orange1]Cannot add link {res_i['Device 1']} <-> {res_i['Device 2']}: two devices have role Spine.[/]")
            continue


        # a, b = sorted([f"{d1}:{p1}", f"{d2}:{p2}"])
        if res_i['Device 1'] == hostname:
            link_a = f"{res_i['Device 1']}:{res_i['Port 1']}"
            link_b = f"{res_i['Device 2']}:{res_i['Port 2']}"

        else: 
            link_b = f"{res_i['Device 1']}:{res_i['Port 1']}"

            link_a = f"{res_i['Device 2']}:{res_i['Port 2']}"

        
        key = f"{link_a}|{link_b}"

        is_changes = False



        # add check links 
        if key in state_info.links.keys():
            subnet = state_info.links[key]
        elif key in state_info.pending_links:
            
            subnet = state_info.pending_links[key].subnet
            is_changes = True

        else:

            # new link
            if link_a in list_used_interfaces.keys() or link_b in list_used_interfaces.keys():
                continue
#                fail(f"parse: Interface {link_a} is already used for link {key}.")
#            if link_b in list_used_interfaces.keys():
                
                
#                fail(f"parse: Interface {link_b} is already used for link {key}.")

            try:
                subnet = next(subnets)
                list_used_interfaces[link_a] = key
                list_used_interfaces[link_b] = key


            except StopIteration:
                fail(f"parse: Pool {settings.underlay_pool} with mask {settings.underlay_mask} is too small.")

            used_subnets.add(subnet)
            
            #state_info.links[key] = subnet
            


            state_info.pending_links[key] = PendingLink(subnet=subnet,
                                                        devices=[res_i['Device 1'], res_i['Device 2']] if res_i['Device 1'] == hostname else [res_i['Device 2'], res_i['Device 1']],
                                                        applied=[])
            is_changes = True




        ip_1, ip_2 = list(subnet.hosts())[:2]

        if res_i['Device 1'] == hostname:
            ip_d1, ip_d2 = ip_1, ip_2
        else:
            ip_d1, ip_d2 = ip_2, ip_1
        
        
        res.at[i, 'IP Device 1'] = f"{ip_d1}/{subnet.prefixlen}"   
        res.at[i, 'IP Device 2'] = f"{ip_d2}/{subnet.prefixlen}"

        res.at[i, 'Description Device 1'] = generate_description(res_i['Device 2'], res_i['Port 2'])  #f"###___{res_i['Device 2']}___{res_i['Port 2']}___###"
        res.at[i, 'Description Device 2'] = generate_description(res_i['Device 1'], res_i['Port 1']) #f"###___{res_i['Device 1']}___{res_i['Port 1']}___###"


        '''interfaces_rows.append({
            'Device': res_i['Device 1'], 'Vrf': None,'Interface': res_i['Port 1'],
            'IP Address': f"{ip_d1}/{subnet.prefixlen}", 'Description': f"###___{res_i['Device 2']}___{res_i['Port 2']}___###", 'Comment': 'Underlay'
        })

        interfaces_rows.append({
            'Device': res_i['Device 2'], 'Vrf': None, 'Interface': res_i['Port 2'],
            'IP Address': f"{ip_d2}/{subnet.prefixlen}", 'Description': f"###___{res_i['Device 1']}___{res_i['Port 1']}___###", 'Comment': 'Underlay'
        })'''


        if is_changes:

            for dev, port, ip, peer, peer_port in (
                (res_i['Device 1'], res_i['Port 1'], ip_d1, res_i['Device 2'], res_i['Port 2']),
                (res_i['Device 2'], res_i['Port 2'], ip_d2, res_i['Device 1'], res_i['Port 1']),
            ):
                if config_devices[dev].hostname not in state_info.pending_links[key].applied:
                    config_devices[dev].interfaces.append(Interface(
                        name=port,
                        ip=str(ip),
                        version=subnet.version,
                        description=f"### {peer}__{peer_port} ###",
                        mask=settings.underlay_mask,
                        dotted_mask=str(subnet.netmask),
                    ))

                    config_devices[dev].ospf_ips.append(str(ip))


                    if dev not in state_info.provisioned:
                        state_info.provisioned[dev] = DeviceStatus.NEW
                    elif state_info.provisioned[dev] == DeviceStatus.NEW:
                        continue
                    elif state_info.provisioned[dev] == DeviceStatus.PROVISIONED:
                        state_info.provisioned[dev] = DeviceStatus.UPDATED
                    else:

                        fail(f"parse: Incorrect status for {dev}. Check state file for {settings.pod}")



        valid.append(i)

    topology_with_ips.append(res.loc[valid])
    




def parse(sheets: dict[str, pd.DataFrame], 
          settings: Settings, 
          deploy: bool = False,
          needed_save_state: bool = False) -> tuple[pd.DataFrame, pd.DataFrame] | None:

    # prepare tables
    devices, topology = prepare_inputs(sheets, settings)


    # load current state
    state_info = load_state(pod=settings.pod, 
                            underlay_pool=settings.underlay_pool, 
                            underlay_mask=settings.underlay_mask, 
                            loopback_pool=settings.loopback_pool,
                            core_pool=settings.p2p_core_pool,
                            core_loopback_pool=settings.core_loopback_pool,
                            core_mask=settings.p2p_core_mask)


    # there are unfinished tasks
    if state_info.pending_run is not None:
        console.print(f"[orange1]There are unfinished tasks:[/] {state_info.pending_run}")
        result = resume_pending_run(state_info, settings)
        if not result:
            return

    if state_info.is_empty():
            path = state_path(settings.pod)
            console.print(f"[yellow]State file {path} already contains data from a previous generation.[/]")
            answer = console.input("[bold cyan]Continue with the existing state or start from scratch (all allocated links and loopbacks will be discarded)? [C]ontinue / [S]tart over:[/] ")
            if answer.strip().lower() in ('s', 'start'):
                state_info = StateInfo()
    


            
    # prepare subnets
    used_subnets = set(state_info.links.values()) | {p.subnet for p in state_info.pending_links.values()}
    used_loopbacks = set(state_info.loopbacks.values())

    
    underlay_subnets = free_subnets(settings.underlay_pool, settings.underlay_mask, used_subnets)
    core_subnets = free_subnets(settings.p2p_core_pool, settings.p2p_core_mask, used_subnets)



    underlay_loopbacks_subnet = free_loopbacks(settings.loopback_pool, used_loopbacks)
    core_loopbacks_subnet = free_loopbacks(settings.core_loopback_pool, used_loopbacks)



    list_used_interfaces = build_port_index(state_info)

    
    
    topology_with_ips = []
    #interfaces_rows = []

    roles = dict(zip(devices['hostname'], devices['role'])) 
    config_devices = {
        d['hostname']: Device(d['hostname'], d['mgmt ip'], d['role'], str(d['vendor']).strip().lower())
        for d in devices.to_dict(orient='records')
    }

    bgp_spine_neighbors = []
    bgp_leaves_neighbors = []

    
    for j, row in devices.iterrows():
        # inter-device links
        
        if row['role'] == Role.SPINE:

            define_ips(topology, row['hostname'], roles, state_info, list_used_interfaces, underlay_subnets,
                               settings, used_subnets, config_devices, topology_with_ips) # interfaces_rows, 



        elif row['role'] == Role.CORE:
            define_ips(topology, row['hostname'], roles, state_info, list_used_interfaces, core_subnets,
                       settings, used_subnets,  config_devices, topology_with_ips) # interfaces_rows,




        # loopbacks 
        if row['hostname'] in state_info.loopbacks:
            ip = state_info.loopbacks[row['hostname']]
        else:
            if row['role'] != Role.CORE:

                try:
                    ip = next(underlay_loopbacks_subnet)

                except StopIteration:
                    fail(f"parse: Range {settings.loopback_pool} is too small.")
                    
            else:
                try:
                    ip = next(core_loopbacks_subnet)
                except StopIteration:
                    fail(f"parse: Range {settings.core_loopback_pool} is too small.")
                    

            used_loopbacks.add(ip)
            state_info.loopbacks[row['hostname']] = ip


        devices.at[j, 'loopback ip'] = f"{ip}/{ip.max_prefixlen}"

        '''interfaces_rows.append({
            'Device': row['hostname'], 'Vrf': None, 'Interface': 'loopback 1',
            'IP Address': f"{ip}/{ip.max_prefixlen}", 'Description': f"###___Underlay_VxLAN___###", 'Comment': 'Underlay loopback'
        })'''

        config_devices[row['hostname']].loopback = Interface(name='loopback 1', 
                                                    ip=str(ip),
                                                    version=ip.version, 
                                                    description="UNDERLAY"  if row['role'] == 'Spine'else "UNDERLAY_VTEP",
                                                    mask=ip.max_prefixlen,
                                                    dotted_mask='255.255.255.255' if ip.version == 4 else '128')
        

        # provisioned status
        if row['hostname'] not in state_info.provisioned or state_info.provisioned[row['hostname']] == DeviceStatus.NEW:
            state_info.provisioned[row['hostname']] = DeviceStatus.NEW
                        # bgp neighbors only unpending devices
            if settings.asn is not None:
                if row['role'] == Role.SPINE:
                    bgp_leaves_neighbors.append(str(ip))

                elif row['role'] in (Role.LEAF, Role.BRDR):
                    bgp_spine_neighbors.append(str(ip))

        



    '''interfaces_df = pd.DataFrame(interfaces_rows, columns=['Device', 'Vrf', 'Interface', 'IP Address', 'Description', 'Comment'])
    interfaces_df = interfaces_df.sort_values(['Device', 'Interface']).reset_index(drop=True)   
    interfaces_df.to_excel(f'interfaces_{settings.pod}.xlsx', sheet_name='interfaces', index=False)   '''     
    

    if len(topology_with_ips) == 0:
        console.print(Panel("No links to process. Do nothing.", style="bold red", expand=False))
        return




    out_dir = Path(CONFIG_DIR) / settings.pod / CURRENT_TIME
    out_dir.mkdir(parents=True, exist_ok=True)

    console.print(f"[green]Directory with configs:[/] [bold underline cyan]{escape(str(out_dir))}[/]")





    # prepare manifest for deploy
    manifest, overall_tasks = render_configs(state_info, config_devices, settings, bgp_spine_neighbors, bgp_leaves_neighbors, out_dir)
    
    
    if overall_tasks > 0:



        console.print(f"Generated configs saved in [bold]{out_dir}[/]")
        #state_info.pending_run = CURRENT_TIME
        if deploy:
            run_deploy(manifest, state_info, out_dir)
        else:
            console.print("[orange1]Deploy skipped (run without flag -d).[/] Configs are saved, nothing was uploaded to devices.")
        
        
        save_manifest(out_dir, manifest)
        
    else:
        console.print("[orange1]Changes is not found.[/]")



    # save state
    if deploy or needed_save_state:
        path = save_state(settings, state_info)
        console.print(f"[green]Current state saved in[/] [bold]{str(path)}[/]")
    
        


    return devices, pd.concat(topology_with_ips, ignore_index=True)



def main() -> None:

    parser = argparse.ArgumentParser(
        prog='generate_clos.py',
        description='Spine/Leaf configuration generator based on topology',
        epilog="Input Excel file format:\n"
            "  Sheet 'devices':\n"
            "    hostname, mgmt ip, role, vendor\n"
            "  Sheet 'topology':\n"
            "    Device 1, Port 1, Device 2, Port 2\n"
            "\n"
            "Examples:\n"
            "  generate_clos.py\n"
            "  generate_clos.py -f other.xlsx -s custom_settings.yaml\n"
            "  generate_clos.py -f other.xlsx -d\n",
        formatter_class=argparse.RawDescriptionHelpFormatter
    )

    parser.add_argument('-f', '--file', type=xlsx_file, default=DEFAULT_FILE_NAME, help='input Excel file (see "Input Excel file format" below), default: %(default)s')
    parser.add_argument('-s', '--settings', type=yaml_file, default=DEFAULT_SETTINGS_FILE_NAME, help='input settings.yaml file, default: %(default)s')
    parser.add_argument('-d', '--deploy', action='store_true', help='needed to deploy')
    parser.add_argument('-S', '--save', action='store_true', help='needed to save state')





    args = parser.parse_args()

    settings = parse_settings(args.settings)

    if settings is None: return



    if not args.file.is_file():
        console.print(Panel(f"Cannot open a topology file {args.file}", style="bold red", expand=False))
    else:
        df = pd.read_excel(args.file, sheet_name=None)

        #with console.status(f"Parsing a topology file [bold]{args.file}[/]..."):
        result_dfs = parse(df, settings, deploy=args.deploy, needed_save_state=args.save)
        

        if result_dfs is not None:
            console.print("[green]Done[/]")


            out_dir = Path(RESULT_DIR)
            out_dir.mkdir(parents=True, exist_ok=True)
            
            final_xlsx = out_dir / f"result_pod_{settings.pod}_{CURRENT_TIME}.xlsx"

            with pd.ExcelWriter(final_xlsx, engine='openpyxl') as writer:
                result_dfs[0].to_excel(writer, sheet_name='devices', index=False)
                result_dfs[1].to_excel(writer, sheet_name='topology', index=False)

            console.print(f"[green/]xlsx saved in[/] [bold]{final_xlsx}[/]")



if __name__ == "__main__":
    main()