from pathlib import Path
from settings import  load_yaml
from models import ManifestDevice, Manifest, DeviceStatus
from vendors import PROFILES
from validation import parse_str, parse_path, parse_address
import yaml


from utils import fail

    

def load_manifest(config_dir: Path) -> Manifest:

    if not config_dir.exists() or not config_dir.is_dir():
        fail(f"load_manifest: Cannot find config directory {config_dir}")


    manifest_dict = load_yaml(config_dir / "manifest.yaml")

    pod = manifest_dict.get('pod')
    if pod is None:
        fail("load_manifest: pod name is None")

    manifest = Manifest(pod=pod)

    vendors = PROFILES.keys()
    device_statuses = [r.value for r in DeviceStatus]


    for hostname, device in (manifest_dict.get('devices') or  {}).items():
        if not isinstance(device, dict):
            fail(f"load_manifest: {hostname}: device entry must be a mapping")
        

        mgmt_ip = parse_address('mgmt_ip', device.get('mgmt_ip'))
        vendor = parse_str('vendor', device.get('vendor'))
        config = parse_path('config_filename', device.get('config'), config_dir)
        device_status = parse_str('device_status', device.get('status'))

        # check vendors
        if not vendor in vendors:
            fail(f"load_manifest: vendor {vendor} is not in vendors.PROFILES.")

        # check device statuses
        if not device_status in device_statuses or device_status == DeviceStatus.PROVISIONED:
            fail(f"load_manifest: incorrect device status {device_status} for manifest.yaml (must be {DeviceStatus.NEW}, {DeviceStatus.FAIL_UPDATED}, {DeviceStatus.UPDATED} or {DeviceStatus.FAIL_PROVISIONED})")





        manifest.devices[hostname] = ManifestDevice(
            mgmt_ip=str(mgmt_ip),
            vendor=vendor,
            config=config,
            status=device_status,
        )


    return manifest




def save_manifest(path: Path, manifest: Manifest) -> None:
    data = {
    'pod': manifest.pod,
    'devices': {
        hostname: {
            'mgmt_ip': dev.mgmt_ip,
            'vendor': dev.vendor,
            'config': Path(dev.config).name,   # только имя файла, как ждёт validate_manifest
            'status': dev.status.value,        # enum -> строка
        }
        for hostname, dev in sorted(manifest.devices.items())
    },
}

    with (path / 'manifest.yaml').open('w', encoding='utf-8') as f:
        yaml.safe_dump(data, f, sort_keys=False, allow_unicode=True)