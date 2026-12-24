# AirDrop research on `pipa`

AirDrop between this port and an iPhone does not work yet. This page records what we have tested on a Xiaomi Pad 6 and what is still missing. No build of this port includes the test kernels or tools below.

## What AirDrop needs

AirDrop runs over Apple Wireless Direct Link (AWDL), a Wi-Fi protocol of its own. The tablet has to hear AWDL frames from the iPhone, send AWDL frames back, and do both during the same session. A protocol stack then has to run AWDL scheduling and the AirDrop transfer on top.

## The stack is already in the ROM

`.p95a27` already ships Google's Mosey stack in `system_ext`: `MoseyApp`, `mosey_server`, `libmosey_daemon_ffi.so`, its init script, and its SELinux domain. Quick Share reports `isProtocolXAvailable: true`. `mosey_server` expects a virtual Wi-Fi interface named `wonder0`, and that interface does not exist on `pipa`. The missing parts are in the kernel and the radio path. The stack itself is present.

## Radio tests on QCA6390

All tests ran on `.p95a27` in December 2026, with a test kernel built from the stock `4.19.246-N0-kernel+` sources. The kernel ships `qcacld-3.0` built in, so Wi-Fi driver changes need a new kernel. Module loading is off.

| Test | Result |
| --- | --- |
| Hear AWDL in monitor mode (`con_mode=4`) | Works. 554 AWDL frames in 60 s on 5745 MHz with AirDrop open on the iPhone, 0 with it closed |
| Send from monitor mode | Fails. The firmware discards every frame |
| Send AWDL action and data frames from the normal Wi-Fi interface, with a small driver patch | Works. The iPhone acknowledged 21 action and 19 data frames out of 100 on 5745 MHz, and Wi-Fi stayed connected |
| Hear AWDL on the normal Wi-Fi interface, with listen windows on the iPhone's channel | Fails. 0 frames on 5745, 2437, and 5220 MHz |
| Same, with a promiscuous receive patch | Fails. 0 AWDL frames reached userspace. Monitor mode heard the same iPhone in the same session |

No test crashed the Wi-Fi firmware. An acknowledgement only proves that a frame reached the iPhone's radio. It does not prove that the iPhone's AWDL stack accepted it.

The upstream Linux driver for this chip (`ath11k`) does not support monitor mode on QCA6390, so desktop AWDL projects cannot run on this radio under Linux.

## Next step

[mosey-edge30-dubai](https://github.com/vcnodev/mosey-edge30-dubai) reports two-way AirDrop with an iPhone on a Motorola Edge 30, which uses a Qualcomm WCN6750 chip and the same `qcacld-3.0` driver family. Its radio results match ours. It receives through a monitor interface running beside the normal Wi-Fi interface (`monitor_mode_concurrency`), sends through a patched normal interface, and adds a virtual `wonder0` device plus a userspace bridge for Mosey. Wi-Fi stays on but disconnected from any network while sharing.

The `pipa` driver has no `monitor_mode_concurrency`. We have a test kernel that backports it and adds `wonder0`, with every new path behind a switch that is off at boot. It has passed offline tests only. The first device test checks whether the QCA6390 firmware accepts a monitor interface next to the normal one. If the firmware refuses, AirDrop over the internal radio ends there, and the remaining option is a USB Wi-Fi adapter.

If it does work, expect these limits: the iPhone must use the "Everyone for 10 minutes" setting, the tablet loses Wi-Fi internet during a transfer, and the feature needs root and the test kernel.

## Credits

- [vcnodev/mosey-edge30-dubai](https://github.com/vcnodev/mosey-edge30-dubai) (GPL-2.0): monitor concurrency approach, `wonder_mosey` driver, and bridge design
- [thelok1s/mosey-extended](https://github.com/thelok1s/mosey-extended) (GPL-2.0): identified `mosey_server` and the `wonder` interface
- [seemoo-lab/owl](https://github.com/seemoo-lab/owl): open AWDL implementation and protocol research
