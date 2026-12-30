![](../../workflows/gds/badge.svg) ![](../../workflows/docs/badge.svg) ![](../../workflows/test/badge.svg) ![](../../workflows/fpga/badge.svg)

# PinSeq24

A programmable 24-bit sequencer for eight bidirectional pins. Two independent 8-byte FIFOs let the host supply TX and drain RX while a protocol program runs.

- [Experiment 12 · Energy per byte from switching activity](docs/exp12.md) · [Power table](tools/exp12_ref/power.csv) · [Run](tools/run_exp12.py)
- [Experiment 11 · Switching UART, SPI and I²C under load](docs/exp11.md) · [102-word image](programs/mix11.asm) · [Run](tools/run_exp11.py)
- [Experiment 10 · Noise rejection, adaptive UART timing and gate replay](docs/exp10.md) · [115-word image](programs/uart_spi_auto10.tasm) · [Run](tools/run_exp10.py)
- [Experiment 9 · UART ↔ SPI bridge with per-frame mode selection](docs/exp9.md) · [61-word image](programs/uart_spi_bridge.tasm) · [Run](tools/run_exp9.py)
- [Experiment 8 · WS2812B, 1-Wire, JTAG and a custom handshake](docs/exp8.md) · [Lab runner](tools/run_exp8.py)
- [Experiment 7 · Formal verification](docs/formal7.md) · [Properties](formal/exp7) · [Proof runner](tools/run_formal7.py)
- [Experiment 6 · Timing-aware assembly and static cycle analysis](docs/timing24.md) · [Responder](programs/responder.tasm) · [UART](programs/uart_tx.tasm)
- [Experiment 5 · Event-driven pulse responder](docs/responder.md) · [16-word program](programs/responder.asm) · [long idle variant](programs/responder_sparse.asm)
- [Experiment 4C · SPI fault injection and checker coverage](docs/spi-faults.md)
- [Experiment 4 · SPI modes 0–3 in one load](docs/spi-modes.md) and [79-word SPI program](programs/spi_modes.asm)
- [Experiment 3 · 128-word program memory](docs/imem128.md) and [one-load I²C, SPI and UART demo](programs/multiprotocol128.asm)
- [Tiny Tapeout pinout and first test](docs/info.md)
- [FIFO instructions, host interface and verification](docs/fifo.md)
- [UART transmit](programs/uart_tx_fifo.asm), [UART receive](programs/uart_rx_fifo.asm) and [full-duplex SPI mode 0](programs/spi_mode0_fifo.asm)
- [I²C controller and single-reset UART, SPI and I²C demo](docs/i2c.md)

## What is Tiny Tapeout?

Tiny Tapeout is an educational project that aims to make it easier and cheaper than ever to get your digital and analog designs manufactured on a real chip.

To learn more and get started, visit https://tinytapeout.com.

## Set up your Verilog project

1. Add your Verilog files to the `src` folder.
2. Edit the [info.yaml](info.yaml) and update information about your project, paying special attention to the `source_files` and `top_module` properties. If you are upgrading an existing Tiny Tapeout project, check out our [online info.yaml migration tool](https://tinytapeout.github.io/tt-yaml-upgrade-tool/).
3. Edit [docs/info.md](docs/info.md) and add a description of your project.
4. Adapt the testbench to your design. See [test/README.md](test/README.md) for more information.

The GitHub action will automatically build the ASIC files using [LibreLane](https://www.zerotoasiccourse.com/terminology/librelane/).

## Enable GitHub actions to build the results page

- [Enabling GitHub Pages](https://tinytapeout.com/faq/#my-github-action-is-failing-on-the-pages-part)

## Resources

- [FAQ](https://tinytapeout.com/faq/)
- [Digital design lessons](https://tinytapeout.com/digital_design/)
- [Learn how semiconductors work](https://tinytapeout.com/siliwiz/)
- [Join the community](https://tinytapeout.com/discord)
- [Build your design locally](https://www.tinytapeout.com/guides/local-hardening/)

## What next?

- [Submit your design to the next shuttle](https://app.tinytapeout.com/).
- Edit [this README](README.md) and explain your design, how it works, and how to test it.
- Share your project on your social network of choice:
  - LinkedIn [#tinytapeout](https://www.linkedin.com/search/results/content/?keywords=%23tinytapeout) [@TinyTapeout](https://www.linkedin.com/company/100708654/)
  - Mastodon [#tinytapeout](https://chaos.social/tags/tinytapeout) [@matthewvenn](https://chaos.social/@matthewvenn)
  - X (formerly Twitter) [#tinytapeout](https://twitter.com/hashtag/tinytapeout) [@tinytapeout](https://twitter.com/tinytapeout)
  - Bluesky [@tinytapeout.com](https://bsky.app/profile/tinytapeout.com)
