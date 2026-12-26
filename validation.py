from pathlib import Path
from constants import console, TEMPLATES, TEMPLATES_DIR, REQUIRED_TEMPLATES
from models import Role
from rich.table import Table
import argparse, pandas as pd, ipaddress
from vendors import PROFILES
from utils import fail




def xlsx_file(value: str) -> Path:
    path = Path(value)
    if path.suffix.lower() != '.xlsx':
        raise argparse.ArgumentTypeError(f"'{value}' must be an .xlsx file")
    if not path.is_file():
        raise argparse.ArgumentTypeError(f"file '{value}' not found")
    return path


def yaml_file(value: str) -> Path:
    path = Path(value)
    if path.suffix.lower() not in ['.yaml', '.yml']:
        raise argparse.ArgumentTypeError(f"'{value}' must be an .yaml file")
    if not path.is_file():
        raise argparse.ArgumentTypeError(f"file '{value}' not found")
    return path



def ip_network(value: str) -> ipaddress.IPv4Network | ipaddress.IPv6Network:
    
    return parse_network('parsing args', value)
 



def validate_devices(devices: pd.DataFrame) -> bool:
    errors = False

    # hostnames, mgmt ip
    for column in ['hostname', 'mgmt ip']:
        dups = devices[devices[column].duplicated()]
        if len(dups) > 0:
            errors = True
            table = Table(title=f'Duplicates in {column}', title_style='bold red', header_style='bold')
            for col in devices.columns:
                table.add_column(str(col))

            for row in dups.itertuples(index=False):
                table.add_row(*(str(v) for v in row))

            console.print(table)

    # only Roles in models.Role
    invalid_role = devices[~devices['role'].isin([r.value for r in Role])]
    if not invalid_role.empty:
        errors = True
        table = Table(title=f'Invalid role (must be in {[r.value for r in Role]})', title_style='bold red', header_style='bold')
        for col in devices.columns:
            table.add_column(str(col))
        for row in invalid_role.itertuples(index=False):
            table.add_row(*(str(v) for v in row))
        console.print(table)



    # vendor in templates
    known_vendors = set(TEMPLATES) | set(PROFILES)

    invalid_vendor = devices[~devices['vendor'].isin(known_vendors)]
    if not invalid_vendor.empty:
        errors = True
        table = Table(title=f"Unknown vendor (must be lowercase, available: {', '.join(sorted(known_vendors))})",
                  title_style='bold red', header_style='bold')
        for col in devices.columns:
            table.add_column(str(col))
        for row in invalid_vendor.itertuples(index=False):
            table.add_row(*(str(v) for v in row))
        console.print(table)
        console.print(f"Vendors should be in {TEMPLATES_DIR} and vendors.PROFILES.")

    missing = {
        v: [f"{m}.j2" for m in REQUIRED_TEMPLATES if not (TEMPLATES_DIR / v / f"{m}.j2").is_file()]
        for v in TEMPLATES
    }
    missing = {v: m for v, m in missing.items() if m}

    if missing:
        errors = True
        table = Table(title=f"Incomplete vendor templates (required: {', '.join(f'{m}.j2' for m in REQUIRED_TEMPLATES)})",
                    title_style='bold red', header_style='bold')
        table.add_column('vendor')
        table.add_column('missing')
        for v, m in missing.items():
            table.add_row(v, ', '.join(m))
        console.print(table)

    return errors



def parse_network(name: str, value_1) -> ipaddress.IPv4Network | ipaddress.IPv6Network:
        if value_1 is None: 
            fail(f"validation.parse_network: {name} is None.")
            #console.print(Panel(f"{name} is None.", style="bold red", expand=False))
            #sys.exit(1)
                
        text = str(value_1)

        if '/' not in text:
            fail(f"validation.parse_network: {name}: network for link subnets or loopbacks must be written in CIDR notation, for example 10.10.10.0/24")
            #console.print(Panel(
            #            f"{name}: network for link subnets or loopbacks must be written in CIDR notation, for example 10.10.10.0/24",
            #            style="bold red", expand=False,
            #        ))
            #sys.exit(1)
        
        try:
        
            return ipaddress.ip_network(text)
        
        except ValueError:
            fail(f"validation.parse_network: {name}: network for link subnets or loopbacks must be written in CIDR notation, for example 10.10.10.0/24")

            '''console.print(Panel(
                f"{name}: network for link subnets or loopbacks must be written in CIDR notation, for example 10.10.10.0/24",
                style="bold red", expand=False,
            ))
            sys.exit(1)'''



def parse_int(name: str, value, lo: int, hi: int) -> int:
    if value is not None: 
        if isinstance(value, bool) or not isinstance(value, int):
            fail(f"parse_int: {name}: '{value}' is not an integer")
        if not lo <= value <= hi:
            fail(f"parse_int: {name}: {value} must be between {lo} and {hi}")
    return value


def parse_address(name: str, value) -> ipaddress.IPv4Address | ipaddress.IPv6Address:
    if value is None: 
        fail(f"parse_address: {name} is None")
        #console.print(Panel(f"{name} is None.", style="bold red", expand=False))
        #sys.exit(1)
                
    text = str(value)
    
    try:
    
        return ipaddress.ip_address(text)
    
    except ValueError:
        fail(f"parse_address: {name}: ip address must be written in ipv4 or ipv6 format, for example 10.10.10.1")
        #console.print(Panel(f"{name}: ip address must be written in ipv4 or ipv6 format, for example 10.10.10.1", style="bold red", expand=False))
        #sys.exit(1)




def parse_network_with_mask(name: str, value_1, value_2) -> tuple[ipaddress.IPv6Network, int] | tuple[ipaddress.IPv4Network, int]:
        
    if value_1 is None or value_2 is None: 
        fail(f"parse_network_with_mask: {name} is None")
        #console.print(Panel(f"{name} is None.", style="bold red", expand=False))
        #sys.exit(1)

    
    addr = parse_network(name, value_1)
    #if addr is None: 
    #    sys.exit(1)


    if isinstance(value_2, bool) or not isinstance(value_2, int):
        fail(f"parse_network_with_mask: {name}: '{value_2}' is not an integer")
        #console.print(Panel(f"{name}: '{value_2}' is not an integer", style="bold red", expand=False,))
        #sys.exit(1)

    if (addr.version == 4 and not 1 <= value_2 <= 31) or (addr.version == 6 and not 1 <= value_2 <= 127):
        if addr.version == 4:
            message = f"parse_network_with_mask: {name}: {value_2} must be between 1 and 31"
        else:
            message = f"parse_network_with_mask: {name}: {value_2} must be between 1 and 127"

        fail(message)

    if addr.prefixlen >= value_2:
        fail(f"parse_network_with_mask: Link subnet prefix length (/{value_2}) must be longer than the network prefix length (/{addr.prefixlen})")

    return (addr, value_2)



def parse_str(name: str, value) -> str:
    if value is None: 
        fail(f"parse_str: {name} is None")

    return str(value)



def parse_vendor(name: str, value) -> str:
    value_str = parse_str(name, value)

    if not value_str in PROFILES.keys():
        fail(f"parse_vendor: {name} vendor {value_str} is not in vendors.PROFILES.")

    return value_str



def parse_port_list(name: str, value) -> tuple[str, ...]:
    if value is None:
        return ()
    if not isinstance(value, list) or not all(isinstance(p, str) and p.strip() for p in value):
        fail(f"parse_port_list: {name} must be a list of port names.")
    ports = tuple(p.strip() for p in value)
    if len(set(ports)) != len(ports):
        fail(f"parse_port_list: {name} contains duplicates.")
    return ports



def parse_path(name: str, value, config_dir: Path) -> Path:
    value_str = parse_str(name, value)

    value_path = config_dir / value_str
    if not value_path.exists():
        fail(f"parse_path: {name} doesn't exist")
    if not value_path.is_file():
        fail(f"parse_path: {name} is dir")
    
    if value_path.suffix.lower() != '.cfg':
        fail(f"parse_path: {name} has incorrect format (.cfg)")


    return value_path



