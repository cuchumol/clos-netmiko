from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from settings import load_secrets
from constants import console, LOG_DIR, BASE_DIR
from vendors import PROFILES, VendorProfile
from models import DeployResult, DeviceLicense
import argparse
from validation import yaml_file
from settings import load_yaml
from utils import fail
from reload_cli import wait_after_reboot
from deploy_cli import set_config
from netmiko import ConnectHandler, BaseConnection
import re
from typing import Callable
from reload_cli import reload_device
from validation import parse_address, parse_vendor
from rich.table import Table
from rich.markup import escape


LicenseInstaller = Callable[[BaseConnection, VendorProfile, str, str, str], DeployResult]
_INSTALLERS: dict[str, LicenseInstaller] = {}



def installer(vendor: str):
    def wrap(fn: LicenseInstaller) -> LicenseInstaller:
        _INSTALLERS[vendor] = fn
        return fn
    return wrap

@installer('arista')
def set_license_arista(conn: BaseConnection, profile: VendorProfile, mgmt_ip: str, tftp_server: str,  vrf: str = None) -> bool:
    
    # get serial nuber
    out = conn.send_command(profile.sn_command, expect_string=profile.prompt)
    if any(error in out for error in profile.error_markers):
        raise RuntimeError(f"{mgmt_ip}: get sn command {profile.sn_command} rejected. Check log file {str(LOG_DIR)}/{mgmt_ip}.log")



    out_lines = out.splitlines()
    idx = next(i for i, l in enumerate(out_lines) if 'Serial Number' in l)
    fields = out_lines[idx + 2].split()
    #print(fields)

    command = f'copy tftp://{tftp_server}/{fields[0]}.txt vrf {vrf} flash:' if vrf is not None else f'copy tftp://{tftp_server}/{fields[0]}.txt flash:'
    #print(command)
    out = conn.send_command(command, expect_string=profile.prompt, read_timeout=60)
    return profile.license_load_status in out



def set_license(mgmt_ip: str, profile: VendorProfile, user, password, secret: str, tftp_server: str, vrf: str = None) -> DeployResult:
    
    deploy_result = DeployResult(
        hostname=mgmt_ip,
        status=False,
    )

    
    try: 
        fn_license_installer = _INSTALLERS[profile.name]
    except KeyError:
        raise ValueError(f'No license installer for {profile.name}')

    try:
        conn = ConnectHandler(
                device_type=profile.netmiko_type, 
                host=mgmt_ip, username=user, password=password,
                session_log=str(LOG_DIR / f"{mgmt_ip}.log"),
                fast_cli=False,
                session_log_file_mode='append',
                secret=secret,
            ) 
        try:


            # privileged mode 
            if not conn.find_prompt().rstrip().endswith('#'):
                out = conn.send_command(profile.enable_command, expect_string=r'[Pp]assword:|#', strip_prompt=False, strip_command=False) 
                if re.search(r'[Pp]assword:', out):
                    out = conn.send_command_timing(secret)
                if any(error in out for error in profile.error_markers) or not conn.find_prompt().rstrip().endswith('#'):
                    raise RuntimeError(f"{mgmt_ip}: failed to enter privileged mode")
                
            # disable paging
            out = conn.send_command(profile.disable_paging, expect_string=profile.prompt)
            if any(error in out for error in profile.error_markers):
                raise RuntimeError(f"{mgmt_ip}: paging command {profile.disable_paging} rejected")


            # set bootstrap config 
            if len(profile.bootstrap_conf) > 0:
                ok = set_config(conn, mgmt_ip, profile, profile.bootstrap_conf)
                if ok:
                    out = conn.send_command(profile.save, expect_string=profile.prompt, read_timeout=60)
                    if any(error in out for error in profile.error_markers):
                        raise RuntimeError(f"{mgmt_ip}: save config {profile.save} rejected")
                else:
                    raise RuntimeError(f"{mgmt_ip}: boostrap config {profile.bootstrap_conf} rejected")

            deploy_result.status = True


            # set license 
            try:
                deploy_result.license_status = fn_license_installer(conn, profile, mgmt_ip, tftp_server, vrf)
            except Exception as exp:
                console.print(f"[bold red]{mgmt_ip}: exception during setting license: {exp}[/]")
                deploy_result.license_status = False

            

            if deploy_result.license_status:
                
                # save config before reload
                out = conn.send_command(profile.save, expect_string=profile.prompt, read_timeout=60)
                if any(error in out for error in profile.error_markers):
                    raise RuntimeError(f"{mgmt_ip}: save config {profile.save} rejected")
                
                # reload
                deploy_result.needs_reboot = True
                reload_device(conn, profile)


        except Exception as exp:
            console.print(f"[bold red]{mgmt_ip}: exception in func set_license: {exp}[/]")

        finally:
            try:
                conn.disconnect()
            except Exception:
                pass

    except Exception as exp:
        console.print(f"[bold red]{mgmt_ip}: exception during connecting (func set_license): {exp}[/]")



    return deploy_result



def load_license_yaml(filename: str) -> tuple[dict[str, DeviceLicense], str]:
    data = load_yaml(filename)
    if data is None:
        fail(f"load_license_yaml: {filename} is incorrect. Format must be like {str(BASE_DIR)}/examples/license_devices.yaml")

    tftp_server = data.get('tftp_server')
    if tftp_server is None:
        fail(f"load_license_yaml: tftp_server cannot be None. Format must be like {str(BASE_DIR)}/examples/license_devices.yaml")
    tftp_server = str(parse_address('tftp_server', tftp_server))

    devices = {}
    for mgmt_ip, value in (data.get('devices') or {}).items():
        if isinstance(value, str):                 # короткая форма
            value = {'vendor': value}
        elif not isinstance(value, dict):
            fail(f"load_license_yaml: {mgmt_ip}: expected vendor or mapping")


        devices[str(parse_address('mgmt_ip', mgmt_ip))] = DeviceLicense(
            vendor=parse_vendor('vendor', value.get('vendor')),
            vrf=value.get('vrf'),                  
        )

    return devices, tftp_server




def check_tftp_server_reachable(mgmt_ip: str, profile: VendorProfile, user, password, secret: str, tftp_server: str, vrf: str) -> None:
    
    result = False
    try:
        conn = ConnectHandler(
                device_type=profile.netmiko_type, 
                host=mgmt_ip, username=user, password=password,
                session_log=str(LOG_DIR / f"{mgmt_ip}.log"),
                fast_cli=False,
                session_log_file_mode='append',
                secret=secret,
            ) 
        try:


            # privileged mode 
            if not conn.find_prompt().rstrip().endswith('#'):
                out = conn.send_command(profile.enable_command, expect_string=r'[Pp]assword:|#', strip_prompt=False, strip_command=False) 
                if re.search(r'[Pp]assword:', out):
                    out = conn.send_command_timing(secret)
                if any(error in out for error in profile.error_markers) or not conn.find_prompt().rstrip().endswith('#'):
                    raise RuntimeError(f"{mgmt_ip}: failed to enter privileged mode")
                
            # disable paging
            out = conn.send_command(profile.disable_paging, expect_string=profile.prompt)
            if any(error in out for error in profile.error_markers):
                raise RuntimeError(f"{mgmt_ip}: paging command {profile.disable_paging} rejected")


            # check connectivity
            command = f"ping {tftp_server}" if vrf is None else f"ping vrf {vrf} {tftp_server}"
            out = conn.send_command(command, expect_string=profile.prompt, read_timeout=30,)

            result = False if not re.search(r'[1-9]\d* (packets )?received', out) else True
                


        except Exception as exp:
            console.print(f"[bold red]{mgmt_ip}: exception in func check_tftp_server_reachable: {exp}[/]")

        finally:
            try:
                conn.disconnect()
            except Exception:
                pass

    except Exception as exp:
        console.print(f"[bold red]{mgmt_ip}: exception during connecting (func check_tftp_server_reachable): {exp}[/]")

    if result:
        console.print(f"[green]{mgmt_ip}: TFTP server {tftp_server} is reachable from device[/]")
    else:
        console.print(f"[red]{mgmt_ip}: TFTP server {tftp_server} is not reachable from device[/]")



    
    




def print_summary(devices: dict[str, DeviceLicense], tftp_server: str) -> None:

    table = Table(title=f'[bold yellow]License installation plan')
    for col in ('mgmt_ip', 'vendor'):
        table.add_column(col)

    for mgmt_ip, info in devices.items():
        table.add_row(mgmt_ip, info.vendor)
    console.print(table)

    console.print(f"TFTP SERVER {tftp_server}")






def main(filename: str, check_connectivity: bool = False):

    # enable_legacy_ssh()


    devices, tftp_server = load_license_yaml(filename)

    LOG_DIR.mkdir(parents=True, exist_ok=True)
    
    
    results: list[DeployResult] = []


    rebooted_devices_count = 0


    secrets = load_secrets()


    print_summary(devices, tftp_server)
    if check_connectivity:
        if len(devices) > 0:
            
            ip, entry = next(iter(devices.items()))
            check_tftp_server_reachable(ip, PROFILES[entry.vendor],secrets.device_user, secrets.device_password, secrets.device_secret, tftp_server, entry.vrf)
                #fail(f"[red]{mgmt_ip}: TFTP server {tftp_server} is not reachable from device[/]")

    answer = console.input("[bold cyan]Install? (Y/N)[/]   ")
    if answer.strip().lower() == 'y': 
        

        with ThreadPoolExecutor(max_workers=10) as pool:
            # license installation

            console.print("[bold green]Step 1:[/] license installation")
            futures = {}

            for mgmt_ip, info in devices.items():
                futures[pool.submit(set_license, 
                                    mgmt_ip=mgmt_ip, profile=PROFILES[info.vendor], 
                                    user=secrets.device_user, password=secrets.device_password, secret=secrets.device_secret,
                                    tftp_server=tftp_server, vrf=info.vrf)] =mgmt_ip

                

            # results of installation
            table = Table(title='[bold yellow]License installation results', header_style="bold")
            for col in ('hostname', 'status', 'reboot'):
                table.add_column(col)

            for future in as_completed(futures):
                mgmt_ip = futures[future]

                try:
                    res = future.result()
                except Exception as exp:
                    res = DeployResult(hostname=mgmt_ip, status=False)
                    console.print(f"[bold red]{mgmt_ip}:[/] unexpected error during upload: {escape(str(exp))}")

                if res.needs_reboot: rebooted_devices_count += 1
                
                results.append(res)

                if res.license_status:
                    status = "[green]OK[/]" if res.needs_reboot else "[red]FAILED to save config before reload[/]"
                elif res.status:
                    status = "[bold red]FAIL to install license[/]"
                else:
                    status = "[bold red]FAIL to configure bootstrap[/]"


                reboot = "waiting" if (res.needs_reboot) else "-"
                table.add_row(res.hostname, status, reboot)


            console.print(table)

        # waiting rebooting devices
        if rebooted_devices_count > 0:
            with ThreadPoolExecutor(max_workers=rebooted_devices_count) as pool:
                console.print(f"[bold green]Step 2:[/] waiting for {rebooted_devices_count} rebooted devices")
                futures2 = {}
                for res in results:
                    if res.status and res.needs_reboot:
                        device = devices[res.hostname]
                        futures2[pool.submit(wait_after_reboot, res.hostname, res.hostname, PROFILES[device.vendor], secrets.device_user, secrets.device_password, secrets.device_secret)] = res.hostname
    
    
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
        




if __name__ == '__main__':

    parser = argparse.ArgumentParser(
        prog='license_cli.py',
        description='License installer',
        epilog=(
            f"Input yaml format in {BASE_DIR}/examples/license_devices.yaml\n"
            "Examples:\n"
            "  license_cli.py -s license_devices.yaml\n"
            "  license_cli.py -s license_devices.yaml -c\n"

        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )

    parser.add_argument('-f', '--file', type=yaml_file, default=f"{BASE_DIR}/examples/license_devices.yaml", help='input yaml file (see "Input yaml file format" below), default: %(default)s')
    parser.add_argument('-c', '--connectivity', action='store_true', help='check connectivity of tftp server for first device in yaml file before installation')
    
    args = parser.parse_args()
    
    main(args.file, args.connectivity)