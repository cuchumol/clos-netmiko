from dataclasses import dataclass, field, fields


PRIVILEGED_MODE_VENDORS = ['cisco', 'eltex', 'b4com']



_PROMPT = r'[\w.\-/]+[>#]\s*$'
_CONFIG_PROMPT = r'[\w.\-/]+\(config[\w\-]*\)#\s*$'


@dataclass(frozen=True)
class Step:
    command: str                     
    prompts: tuple[tuple[str, str], ...] = field(default_factory=tuple)
    timeout: int = 60  


@dataclass(frozen=True)
class VendorProfile:
    name: str
    prompt: str
    config_prompt: str
    enter_config: str = 'configure terminal'
    exit_config: str = 'end'
    save: str = 'write memory'
    reboot: str = 'reload'
    legacy_ssh: bool = False
    error_markers: tuple[str, ...] = ('% Invalid', '% Incomplete', '% Ambiguous', 'Unknown command', 'denied')
    disable_paging: str = 'terminal length 0'
    netmiko_type: str = 'generic'
    needs_enable: bool = False

    needs_reboot: bool = False
    reboot_save_q: str = r'save\?|\[yes/no'
    reboot_confirm_q: str = r'\[confirm\]|\[y/n\]'
    
    enable_command: str = 'enable'

    
    sn_command: str = 'show inventory | include SN'
    sn_regex: str = r'SN:\s*([A-Z0-9]+)'
    license_load_status: str = 'License file licensefile was installed'
    check_license: str = ''

    
    bootstrap_exec: tuple[str, ...] = field(default_factory=tuple)
    bootstrap_conf: tuple[str, ...] = field(default_factory=tuple)



PROFILES: dict[str, VendorProfile] = {
    
    'cisco': VendorProfile(
        name='cisco',
        prompt=_PROMPT,
        config_prompt=_CONFIG_PROMPT,
        legacy_ssh=True,
        bootstrap_conf=(
            'lldp run',
        )
    ),

    'arista': VendorProfile(
        name='arista',
        prompt=_PROMPT,
        config_prompt=_CONFIG_PROMPT,
        sn_command='show inventory',
        bootstrap_conf=('service routing protocols model multi-agent',),
        license_load_status='Copy completed successfully.'
    )
}