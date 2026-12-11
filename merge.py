import sys
from pathlib import Path
import pandas as pd

def merge_xlsx(folder: str = '.', output: str = 'merged.xlsx', add_source: bool = False):
    out_path = Path(output).resolve()
    files = sorted(
        p for p in Path(folder).glob('*.xlsx')
        if p.resolve() != out_path and not p.name.startswith('~$')  
    )
    if not files:
        sys.exit(f"No xlsx files found in {folder}")

    merged: dict[str, list[pd.DataFrame]] = {}
    for f in files:
        for sheet, df in pd.read_excel(f, sheet_name=None).items():
            if add_source:
                df.insert(0, 'source_file', f.name)
            merged.setdefault(sheet, []).append(df)

    with pd.ExcelWriter(out_path) as writer:
        for sheet, dfs in merged.items():
            result = pd.concat(dfs, ignore_index=True)
            result = result.drop_duplicates()
            result.to_excel(writer, sheet_name=sheet[:31], index=False)  
            print(f"{sheet}: {len(result)} rows from {len(dfs)} files")

if __name__ == '__main__':
    merge_xlsx(*(sys.argv[1:3]))