"""Metasploit-Style KeevGO CLI Banner & Progress Presentation."""

from __future__ import annotations

import os
import sys

if os.name == "nt":
    try:
        os.system("")  # Enable ANSI VT100 colors on Windows cmd/PowerShell
    except Exception:
        pass

CYAN = "\033[96m"
BLUE = "\033[94m"
GREEN = "\033[92m"
YELLOW = "\033[93m"
RED = "\033[91m"
MAGENTA = "\033[95m"
BOLD = "\033[1m"
DIM = "\033[2m"
RESET = "\033[0m"

KEEVGO_ASCII = r"""
  _  __               ____  ___
 | |/ /___  ___ __ __/ ___|/ _ \
 | ' // _ \/ -_) V / |  _| | | |
 |_|\_\___/\___|\_/ \____|\___/
"""


def print_keevgo_banner(
    channel_id: str = "",
    relay_url: str = "",
    mode: str = "GLOBAL VPS COMMAND MODE",
) -> None:
    print(f"{CYAN}{BOLD}{KEEVGO_ASCII}{RESET}")
    print(f"  {MAGENTA}{BOLD}=[ KeevGO Distributed Compute Grid v2.0 ]={RESET}")
    print(f"  {DIM}+ -- --=[ Mode     : {mode}{RESET}")
    if relay_url:
        print(f"  {DIM}+ -- --=[ Relay    : {relay_url}{RESET}")
    if channel_id:
        print(f"  {DIM}+ -- --=[ Channel  : {channel_id}{RESET}")
    print()


def print_step(step_num: int, total: int, title: str, detail: str = "", status: str = "INFO") -> None:
    tag_color = {
        "INFO": BLUE,
        "OK": GREEN,
        "WARN": YELLOW,
        "ERR": RED,
    }.get(status.upper(), BLUE)
    prefix = f"{tag_color}{BOLD}[{step_num}/{total}]{RESET}"
    msg = f"{prefix} {BOLD}{title}{RESET}"
    if detail:
        msg += f" {DIM}— {detail}{RESET}"
    print(msg, flush=True)


def print_command_table() -> None:
    print(f"\n{CYAN}{BOLD}  KeevGO Node Commands:{RESET}")
    print(f"    {GREEN}status{RESET}     Show live CPU, GPU, memory, and compute guard state")
    print(f"    {GREEN}pause{RESET}      Pause incoming compute grid tasks on this node")
    print(f"    {GREEN}resume{RESET}     Resume accepting compute grid tasks")
    print(f"    {GREEN}hardware{RESET}   Print deep hardware capability summary")
    print(f"    {RED}revoke{RESET}     Delete encrypted node bundle and disconnect\n")
    sys.stdout.flush()
