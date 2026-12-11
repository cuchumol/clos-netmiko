from netmiko import ConnectHandler
from models import DeployResult, StateInfo, DeviceStatus, Manifest, ManifestDevice
from vendors import VendorProfile, PRIVILEGED_MODE_VENDORS, PROFILES
from constants import console, LOG_DIR
import re
from enable_ssh_legacy_keys import enable_legacy_ssh
from settings import load_secrets
from pathlib import Path
from reload_cli import reload_device, wait_after_reboot

from concurrent.futures import ThreadPoolExecutor, as_completed



from rich.table import Table
from rich.markup import escape




def set_config(conn, hostname: str, profile: VendorProfile, commands: list[str]) -> bool:
    conn.send_command(profile.enter_config, expect_string=profile.config_prompt)
    status = True
    try:
        for command in commands:
            command = command.strip()
            if not command or command.startswith('!') or command.startswith('#'):
                continue
            out = conn.send_command(command, expect_string=profile.config_prompt, read_timeout=30)
            if any(m in out for m in profile.error_markers):
                raise RuntimeError(f'{command!r} -> {out.strip()}')
    except Exception as exp:
        console.print(f"[bold red]{hostname}:[/] unexpected error set config : {escape(str(exp))}")
        status = False
        
    finally:
        try:
            conn.send_command(profile.exit_config, expect_string=profile.prompt)
        except Exception as exp:
            console.print(f"[bold red]{hostname}:[/] unexpected error during exit from config view : {escape(str(exp))}")
            status = False
        

    return status


def provision(hostname: str, mgmt_ip: str, profile: VendorProfile, user, password, secret: str, config_file: Path) -> DeployResult:
    
    deploy_result = DeployResult(
        hostname=hostname,
        status=False,
        needs_reboot=profile.needs_reboot
    )

    

    try:
        conn = ConnectHandler(
                device_type=profile.netmiko_type, 
                host=mgmt_ip, username=user, password=password,
                session_log=str(LOG_DIR / f"{hostname}.log"),
                fast_cli=False,
                session_log_file_mode='append',
                secret=secret,
            ) 
        try:


            # privileged mode 
            if profile.name in PRIVILEGED_MODE_VENDORS:
                #if device.vendor == 'cisco':
                #    if not conn.check_enable_mode():
                #        conn.enable()
                #else:
                    if not conn.find_prompt().rstrip().endswith('#'):
                        out = conn.send_command(profile.enable_command, expect_string=r'[Pp]assword:|#', strip_prompt=False, strip_command=False) 
                        if re.search(r'[Pp]assword:', out):
                            out = conn.send_command_timing(secret)
                        if any(error in out for error in profile.error_markers) or not conn.find_prompt().rstrip().endswith('#'):
                            raise RuntimeError(f"{hostname}: failed to enter privileged mode")
                        
            # disable paging
            out = conn.send_command(profile.disable_paging, expect_string=profile.prompt)
            if any(error in out for error in profile.error_markers):
                raise RuntimeError(f"{hostname}: paging command {profile.disable_paging} rejected")


            if len(profile.bootstrap_exec) > 0:
                for command in profile.bootstrap_exec:
                    out = conn.send_command(command, expect_string=profile.prompt)
                    if any(error in out for error in profile.error_markers):
                        raise RuntimeError(f"{hostname}: bootstrap_exec command {command} rejected")


            if len(profile.bootstrap_conf) > 0:
                ok = set_config(conn, hostname, profile, profile.bootstrap_conf)
                if ok:
                    out = conn.send_command(profile.save, expect_string=profile.prompt, read_timeout=60)
                    if any(error in out for error in profile.error_markers):
                        raise RuntimeError(f"{hostname}: save config {profile.save} rejected")
                else:
                    raise RuntimeError(f"{hostname}: boostrap config {profile.bootstrap_conf} rejected")
            

            config_commands = config_file.read_text(encoding='utf-8').splitlines()
            ok = set_config(conn, hostname, profile, config_commands)
            
            if ok:
                out = conn.send_command(profile.save, expect_string=profile.prompt, read_timeout=60)
                if any(error in out for error in profile.error_markers):
                    raise RuntimeError(f"{hostname}: save config {profile.save} rejected")
            else:
                raise RuntimeError(f"{hostname}: set config from {config_file} rejected")


            if profile.needs_reboot:
                console.print(f"[bold red]{hostname} reboots[/]")
                reload_device(conn, profile)

            deploy_result.status = True

        except Exception as exp:
            console.print(f"[bold red]{hostname}: exception during provisioning: {exp}[/]")

        finally:
            try:
                conn.disconnect()
            except Exception:
                pass

    except Exception as exp:
        console.print(f"[bold red]{hostname}: exception during connecting (func provision): {exp}[/]")



    return deploy_result




def add_links(hostname: str, mgmt_ip: str,  profile: VendorProfile, user, password, secret: str, config_file: Path) -> DeployResult:
    
    
    
    deploy_result = DeployResult(
        hostname=hostname,
        status=False,
    )

    

    try:
        conn = ConnectHandler(
                device_type=profile.netmiko_type, 
                host=mgmt_ip, username=user, password=password,
                session_log=str(LOG_DIR / f"{hostname}.log"),
                fast_cli=False,
                session_log_file_mode='append',
                secret=secret,
            ) 
        try:


            # privileged mode 
            if profile.name in PRIVILEGED_MODE_VENDORS:
                #if device.vendor == 'cisco':
                #    if not conn.check_enable_mode():
                #        conn.enable()
                #else:
                    if not conn.find_prompt().rstrip().endswith('#'):
                        out = conn.send_command(profile.enable_command, expect_string=r'[Pp]assword:|#', strip_prompt=False, strip_command=False) 
                        if re.search(r'[Pp]assword:', out):
                            out = conn.send_command_timing(secret)
                        if any(error in out for error in profile.error_markers) or not conn.find_prompt().rstrip().endswith('#'):
                            raise RuntimeError(f"{hostname}: failed to enter privileged mode")
                        
            # disable paging
            out = conn.send_command(profile.disable_paging, expect_string=profile.prompt)
            if any(error in out for error in profile.error_markers):
                raise RuntimeError(f"{hostname}: paging command {profile.disable_paging} rejected")


            

            config_commands = config_file.read_text(encoding='utf-8').splitlines()
            ok = set_config(conn, hostname, profile, config_commands)
            
            if ok:
                out = conn.send_command(profile.save, expect_string=profile.prompt, read_timeout=60)
                if any(error in out for error in profile.error_markers):
                    raise RuntimeError(f"{hostname}: save config {profile.save} rejected")
            else:
                raise RuntimeError(f"{hostname}: set config from {config_file} rejected")


            deploy_result.status = True

        except Exception as exp:
            console.print(f"[bold red]{hostname}: exception during adding links: {exp}[/]")

        finally:
            try:
                conn.disconnect()
            except Exception:
                pass

    except Exception as exp:
        console.print(f"[bold red]{hostname}: exception during connecting (func add_links): {exp}[/]")



    return deploy_result












def ddeploy(devices: dict[str, ManifestDevice], config_dir: Path) -> dict[str, ManifestDevice]: # config_devices: dict[str, Device]
    secrets = load_secrets()


   # print(devices)


    #user = os.getenv('USER')
    #password = os.getenv('PASSWORD')
    #secret = os.getenv('SECRET')

    enable_legacy_ssh()


    results: list[DeployResult] = []


    rebooted_devices_count = 0
   # if_failes = False
    LOG_DIR.mkdir(parents=True, exist_ok=True)


    with ThreadPoolExecutor(max_workers=10) as pool:
        # deploy
        console.print("[bold green]Step 1:[/] deploying configurations")
        futures = {}

        for hostname, device in devices.items():
            if device.status in {DeviceStatus.NEW, DeviceStatus.FAIL_PROVISIONED}:
                futures[pool.submit(provision, 
                                    mgmt_ip=device.mgmt_ip, hostname=hostname, profile=PROFILES[device.vendor], 
                                    user=secrets.device_user, password=secrets.device_password, secret=secrets.device_secret,
                                    config_file= config_dir / f"{hostname}.cfg")] = hostname

            elif device.status in {DeviceStatus.UPDATED, DeviceStatus.FAIL_UPDATED}:
                futures[pool.submit(add_links, 
                                    mgmt_ip=device.mgmt_ip, hostname=hostname, profile=PROFILES[device.vendor], 
                                    user=secrets.device_user, password=secrets.device_password, secret=secrets.device_secret,
                                    config_file= config_dir / f"{hostname}.cfg")] = hostname

            

        # results of deploying
        table = Table(title='Deploy configuration results', header_style="bold")
        for col in ('hostname', 'status', 'reboot'):
            table.add_column(col)

        for future in as_completed(futures):
            hostname = futures[future]

            try:
                res = future.result()
            except Exception as exp:
                res = DeployResult(hostname=hostname, status=False)
                console.print(f"[bold red]{hostname}:[/] unexpected error during upload: {escape(str(exp))}")

            if res.status and res.needs_reboot: rebooted_devices_count += 1
            
            results.append(res)

            if res.status:
                devices[hostname].status = DeviceStatus.PROVISIONED
                
                # complete state_info

               # mark_link_applied(hostname, state_info)


                status = "[green]OK[/]"
            else:
                devices[hostname].status = DeviceStatus.FAIL_PROVISIONED if devices[hostname].status in (DeviceStatus.NEW, DeviceStatus.FAIL_PROVISIONED) else DeviceStatus.FAIL_UPDATED

                status = "[bold red]FAIL[/]"

            reboot = "waiting" if (res.status and res.needs_reboot) else "-"
            table.add_row(res.hostname, status, reboot)


        console.print(table)



        # wait rebooted devices
    if rebooted_devices_count > 0:
        with ThreadPoolExecutor(max_workers=rebooted_devices_count) as pool:
            console.print(f"[bold green]Step 2:[/] waiting for {rebooted_devices_count} rebooted devices")
            futures2 = {}
            for res in results:
                if res.status and res.needs_reboot:
                    device = devices[res.hostname]
                    futures2[pool.submit(wait_after_reboot, res.hostname, device.mgmt_ip, PROFILES[device.vendor], secrets.device_user, secrets.device_password, secrets.device_secret)] = res.hostname


            # results of rebooting
            table = Table(title='Device rebooting results', header_style="bold")
            for col in ('hostname', 'available'):
                table.add_column(col)
            
            
            for future in as_completed(futures2):
                hostname = futures2[future]

                try:
                    res = future.result()
                except Exception as exp:
                    console.print(f"[bold red]{hostname}:[/] unexpected error while waiting for reboot: {escape(str(exp))}")
                    res = False

                if not res:
                    console.print(f"[bold red]{hostname}: cannot wait after reboot[/]")

                table.add_row(hostname, "[green]OK[/]" if res else "[bold red]CONNECTION TIMEOUT[/]")

            console.print(table)



    #if if_failes:
    #    state_info.pending_run = config_dir.name



    return {h: d for h, d in devices.items() if d.status != DeviceStatus.PROVISIONED}







def print_summary(manifest: Manifest, state_info: StateInfo) -> None:

    MODE_STYLES = {
        DeviceStatus.NEW:              ("provision",       "bold green"),
        DeviceStatus.FAIL_PROVISIONED: ("retry provision", "bold red"),
        DeviceStatus.UPDATED:          ("update",          "bold #FF8C00"),
        DeviceStatus.FAIL_UPDATED:     ("retry update",    "bold red"),
        DeviceStatus.PROVISIONED:      ("OK",              "dim green"),
    }


    table = Table(title=f'[bold yellow]Deploy plan for pod {manifest.pod}', header_style='bold')
    link_table = Table(title='[bold yellow]Links', header_style='bold')
    for col in ('hostname', 'vendor', 'mgmt ip', 'loopback', 'mode'):
        table.add_column(col)
    for col in ('link', 'network', 'ip 1', 'ip 2'):
        link_table.add_column(col)

    for hostname, device in manifest.devices.items():
        label, style = MODE_STYLES.get(device.status, (str(device.status), "bold magenta"))
        mode = f"[{style}]{label}[/]"

        loopback = state_info.loopbacks.get(hostname)
        table.add_row(
            hostname,
            device.vendor,
            str(device.mgmt_ip),
            f"{loopback}/{loopback.max_prefixlen}" if loopback else "-",
            mode,
        )

    for link, info in state_info.pending_links.items():
        hosts = info.subnet.hosts()
        ip_1 = next(hosts)
        ip_2 = next(hosts)

        link_table.add_row(
            link,
            str(info.subnet),
            f"[bold red]{ip_1}[/]" if info.devices[0] not in info.applied else str(ip_1),
            f"[bold red]{ip_2}[/]" if info.devices[1] not in info.applied else str(ip_2),
        )

    console.print(table)
    console.print(link_table)


