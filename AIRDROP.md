# AirDrop research on `pipa`

**2026-12-25: AirDrop is not available in the public ROM.** The Xiaomi Pad 6 received and sent Apple Wireless Direct Link (AWDL) frames in separate tests. We have not yet transferred a file between the tablet and an iPhone. The experimental kernels and tools stay out of the release packages.

## Why Quick Share still needs a driver change

`.p95a27` includes `MoseyApp` and `mosey_server` in `system_ext`. Quick Share reports `isProtocolXAvailable: true`, but that flag alone does not mean the devices can discover each other. Mosey expects a virtual Wi-Fi interface called `wonder0`. The standard K1 kernel does not provide it.

## Radio tests on QCA6390

We ran L3 and L3b on `.p95a27` with experimental kernels based on `4.19.246-N0-kernel+`. Both runs finished without a Wi-Fi firmware crash.

| On-device test | Result |
| --- | --- |
| L3: receive in monitor mode | The tablet heard 554 AWDL frames on 5745 MHz with AirDrop open on the iPhone and none with it closed. |
| L3: send in monitor mode | The firmware discarded every test frame. |
| L3: send through the normal Wi-Fi interface | On 5745 MHz, the iPhone acknowledged 21 of 100 action frames and 19 of 100 data frames. The tablet stayed connected to the router. |
| L3 and L3b: receive through the normal Wi-Fi interface | No AWDL action frames reached the app on 5745, 2437 or 5220 MHz, even with the L3b receive patch. |
| L3b: switch back to monitor mode | In 30 seconds per channel, the tablet heard 389 AWDL action frames on 5745 MHz and 104 on 2437 MHz. We did not confirm the sender in this run. |

A Wi-Fi acknowledgement means the receiving radio got a frame. It does not show that AirDrop accepted the contents.

## L3c offline results

L3c tests a design from the Motorola Edge 30 project linked below. The test kernel adds a monitor interface (`mon0`) alongside the normal Wi-Fi interface (`wlan0`). A bridge connects both to Mosey through `wonder0`. We have not tested this combination on the Pad 6 radio yet.

On 2026-12-25, all 174 session tests, 129 unit tests and both QEMU suites (33 and 9 checks) passed an independent rerun. These tests covered Wi-Fi recovery, log redaction, frame filtering and transfer reporting. A late failure after a completion message now counts as a failed transfer.

## What still needs a device test

The first test is whether `mon0` can keep receiving AWDL frames while `wlan0` sends them. If that works, we can check whether Mosey stays running and whether the tablet and iPhone show up in Quick Share or AirDrop. We count a transfer only when the photo arrives and opens on the receiving device. Each direction needs its own test.

This experiment requires root and a test kernel. The tablet disconnects from the Wi-Fi network during testing. We also need to confirm that Wi-Fi reconnects and restores its scan and auto-join settings afterward.

## Credits

- [vcnodev/mosey-edge30-dubai](https://github.com/vcnodev/mosey-edge30-dubai) (GPL-2.0): monitor concurrency approach, `wonder_mosey` driver, and bridge design
- [thelok1s/mosey-extended](https://github.com/thelok1s/mosey-extended) (GPL-2.0): identified `mosey_server` and the `wonder` interface
- [seemoo-lab/owl](https://github.com/seemoo-lab/owl): open AWDL implementation and protocol research
