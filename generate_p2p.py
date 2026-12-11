import argparse, pandas as pd
from validation import xlsx_file, ip_network
from constants import DEFAULT_FILE_NAME, RESULT_DIR, console, CURRENT_TIME
import ipaddress
from utils import free_subnets, generate_description
from rich.panel import Panel
from pathlib import Path







def generate_p2p(df: pd.DataFrame, network: ipaddress.IPv6Network | ipaddress.IPv4Network, mask: int):
    

    subnets = free_subnets(network, mask, ())
    df[['IP Device 1',  'IP Device 2', 'Description Device 1', 'Description Device 2']] = None


    
    for i, row in df.iterrows():
        subnet = next(subnets)
        ip_1, ip_2 = list(subnet.hosts())[:2]

        df.at[i, 'IP Device 1'] = f"{ip_1}/{subnet.prefixlen}"
        df.at[i, 'IP Device 2'] = f"{ip_2}/{subnet.prefixlen}"
        df.at[i, 'Description Device 1'] = generate_description(row['Device 2'], row['Port 2'])
        df.at[i, 'Description Device 2'] = generate_description(row['Device 1'], row['Port 1'])




    out_dir = Path(RESULT_DIR)
    out_dir.mkdir(parents=True, exist_ok=True)


    net_str = str(network).replace('/', '_')
    final_xlsx = out_dir / f"result_{net_str}_{mask}___{CURRENT_TIME}.xlsx"
    print(final_xlsx)
    with pd.ExcelWriter(final_xlsx, engine='openpyxl') as writer:

        df.to_excel(writer, sheet_name='topology', index=False)

    console.print(f"[green/]generated ips saved in[/] [bold]{final_xlsx}[/]")



def main() -> None:

    parser = argparse.ArgumentParser(
        prog='generate_p2p.py',
        description='IP generator for links based on topology',
        epilog="Input Excel file format:\n"
            "    Device 1, Port 1, Device 2, Port 2\n"
            "\n"
            "Examples:\n"
            "  generate_p2p.py -f other.xlsx -s custom_settings.yaml\n",
        formatter_class=argparse.RawDescriptionHelpFormatter
    )

    parser.add_argument('-f', '--file', type=xlsx_file, default=DEFAULT_FILE_NAME, help='input Excel file (see "Input Excel file format" below), default: %(default)s')
    parser.add_argument('-n', '--network', type=ip_network, default="10.0.0.0/24", help='input network, default: %(default)s')
    parser.add_argument('-m', '--mask', type=int, default=30, help='input network p2p mask, default: %(default)s')







    args = parser.parse_args()
    if not args.file.is_file():
        console.print(Panel(f"Cannot open a topology file {args.file}", style="bold red", expand=False))
    else:
        df = pd.read_excel(args.file)
        
        generate_p2p(df, args.network, args.mask)




if __name__ == "__main__":
    main()