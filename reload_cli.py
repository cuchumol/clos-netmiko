from vendors import VendorProfile
from paramiko.ssh_exception import SSHException
import re, time
from netmiko import ConnectHandler, NetmikoAuthenticationException, NetmikoTimeoutException, BaseConnection
from constants import LOG_DIR, console
from rich.markup import escape
from icmplib import ping


TIMEOUT_EXCEPTIONS = (OSError, EOFError, SSHException,
               NetmikoTimeoutException, NetmikoAuthenticationException)


def reload_device(conn, profile: VendorProfile) -> None:
    try:
        out = conn.send_command(profile.reboot, expect_string=f'{profile.reboot_save_q}|{profile.reboot_confirm_q}|{profile.prompt}', strip_prompt=False, strip_command=False)
        
        if re.search(profile.reboot_save_q, out, re.I):
            out = conn.send_command('y', expect_string=f'{profile.reboot_confirm_q}|{profile.prompt}',strip_prompt=False, strip_command=False,)

        if re.search(profile.reboot_confirm_q, out, re.I):
            conn.write_channel('y\n')
            time.sleep(3)
        
    except TIMEOUT_EXCEPTIONS:
        pass



def wait_and_reconnect(hostname: str, mgmt_ip: str, profile: VendorProfile, user: str, password: str, secret: str, 
                       timeout: int = 300, interval: int = 30) -> BaseConnection:
    end = time.monotonic() + timeout
    time.sleep(3*interval)


    last_error = 'no ICMP reply'
    while time.monotonic() < end:
        if ping(mgmt_ip, count=5, privileged=False).is_alive:
            try:
                conn = ConnectHandler(
                    device_type=profile.netmiko_type, 
                    host=mgmt_ip, username=user, password=password,
                    session_log=str(LOG_DIR / f"{hostname}.log"),
                    fast_cli=False,
                    secret=secret,
                ) 
                return conn
            except TIMEOUT_EXCEPTIONS as exp:
                last_error = exp
        time.sleep(interval)




    raise TimeoutError(f"{hostname}: not back in {timeout}s: {last_error}")



def wait_after_reboot(hostname: str, mgmt_ip: str, profile: VendorProfile, user: str, password: str, secret: str) -> bool:
    
    ok = False
    
    try:
        conn = wait_and_reconnect(hostname, mgmt_ip, profile, user, password, secret)
        conn.disconnect()
        ok = True
    except Exception as exp:
        console.print(f"[bold red]{hostname}:[/] cannot reconnect after reboot: {escape(str(exp))}")

    return ok
